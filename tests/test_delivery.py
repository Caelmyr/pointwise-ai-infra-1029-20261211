from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from harbormoe.delivery.service import Broker
from harbormoe.diagnostics.contracts import field_request


class TestDelivery(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(':memory:')
        self.addCleanup(self.connection.close)
        self.broker = Broker(self.connection)

    def test_publish_and_read_selected_positions(self):
        receipt = self.broker.push(field_request())
        self.assertEqual(receipt['revision'],1)
        self.assertEqual(self.broker.retrieve('quay','shift-call'),receipt)
        note = {'client':'quay','job':'shift-call','positions':[2,1,0]}
        selected = self.broker.via_positions(note)
        self.assertEqual(selected['revision'],1)
        self.assertEqual([row['value'] for row in selected['selected']],[6,None,20])
        self.assertEqual([row['position'] for row in selected['selected']],[2,1,0])

    def test_sqlite_keeps_archive_after_reopen(self):
        with TemporaryDirectory() as directory:
            filename = Path(directory)/'replies.db'
            with closing(sqlite3.connect(filename)) as conn:
                db = Broker(conn)
                saved = db.push(field_request(ready=False))
            with closing(sqlite3.connect(filename)) as conn:
                db = Broker(conn)
                actual = db.history('quay','shift-call',10)
                self.assertEqual(actual,[saved])
                self.assertEqual(db.retrieve('quay','shift-call',1)['output']['slots'][0]['status'],'waiting')

    def test_revision_diff_and_overview(self):
        self.broker.push(field_request(ready=False))
        self.broker.push(field_request())
        comparison = self.broker.differences('quay','shift-call',1,2)
        self.assertEqual(len(comparison['positions']),1)
        change = comparison['positions'][0]
        self.assertEqual(change['position'],0)
        self.assertIsNone(change['before']['value'])
        self.assertEqual(change['after']['value'],20)
        self.assertEqual(self.broker.overview('quay','shift-call')['states'],{'pad':1,'ready':2})

    def test_client_names_scope_edition_and_jobs(self):
        a = self.broker.push(field_request())
        archived = self.broker.push(dict(field_request(ready=False),client='other'))
        self.assertEqual(a['revision'],archived['revision'])
        self.assertEqual(self.broker.jobs('quay'),{'shift-call':1})
        report = self.broker.changed_jobs('quay',{'shift-call':0,'untracked':4})
        self.assertEqual(report['unknown'],['untracked'])
        self.assertEqual(report['jobs']['shift-call'],{'last_seen':0,'revision':1})
        self.assertEqual(self.broker.changed_jobs('quay',{'shift-call':1})['jobs'],{})

    def test_exclusive_right_and_empty_spans(self):
        self.broker.push(field_request())
        page = self.broker.slice('quay','shift-call',1,3)
        self.assertEqual([item['position'] for item in page['positions']],[1,2])
        self.assertEqual(page['total'],3)
        self.assertEqual(self.broker.slice('quay','shift-call',3,3)['positions'],[])
        with self.assertRaises(ValueError):
            self.broker.slice('quay','shift-call',1,4)

    def test_timeline_skips_same_position_state(self):
        self.broker.push(field_request(ready=False))
        self.broker.push(field_request())
        self.broker.push(field_request())
        result = self.broker.timeline('quay','shift-call',0,10)
        self.assertEqual([row['revision'] for row in result],[1,2])
        self.assertEqual([row['state']['value'] for row in result],[None,20])
        span = self.broker.span_stability('quay','shift-call',0,3)
        self.assertEqual(span['observed'],[0,2])
        self.assertFalse(span['complete'])
        self.assertEqual(span['changed'],[])

    def test_failure_does_not_leave_partial_revision(self):
        self.connection.execute("CREATE TRIGGER block_publish BEFORE INSERT ON responses BEGIN SELECT RAISE(ABORT, 'write failed'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError,'write failed'):
            self.broker.push(field_request())
        self.assertEqual(self.broker.jobs('quay'),{})
        self.connection.execute('DROP TRIGGER block_publish')
        self.assertEqual(self.broker.push(field_request())['revision'],1)
