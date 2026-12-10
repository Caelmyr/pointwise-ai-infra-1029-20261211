from copy import deepcopy
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from harbormoe.__main__ import main
from harbormoe.console.contracts import encode, headers, parse_content
from harbormoe.console.routes import Console
from harbormoe.diagnostics.contracts import field_request


class TestConsole(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'dispatch.db'
        self.console = Console(self.path)
        self.fixture = field_request()
        self.endpoint = '/reply?client=quay&job=shift-call'

    def post(self,route,body=None,expected=200):
        status,output = self.console.act('POST',route,self.fixture if body is None else body)
        self.assertEqual(status,expected,output)
        return output

    def get(self,route,expected=200):
        status,output = self.console.act('GET',route,{})
        self.assertEqual(status,expected,output)
        return output

    def test_health_and_actual_business_routes(self):
        self.assertEqual(self.get('/healthz'),{'status':'up'})
        inventory = self.get('/routes')
        self.assertIn('POST /publish',inventory)
        self.assertIn('GET /reply',inventory)
        self.assertIn('POST /dispatch-groups',inventory)
        detail = self.get('/publish',405)
        self.assertEqual(headers(405,detail,encode(detail))['Allow'],'POST')

    def test_body_eof_and_nontext_representation(self):
        message = {'id':'直播'}
        wire = encode(message)
        self.assertEqual(parse_content(BytesIO(wire),str(len(wire))),message)
        self.assertEqual(headers(200,message,wire)['Content-Length'],str(len(wire)))
        for value in ('0','50','-1','bad','32000001'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                parse_content(BytesIO(wire),value)
        self.assertEqual(self.post('/preview',[],400)['status'],'invalid')

    def test_preview_and_publish_match_exactly_then_read_back(self):
        expected = self.post('/preview')
        sent = self.post('/publish')
        self.assertEqual(sent['identity'],expected['identity'])
        self.assertEqual(sent['output'],expected['output'])
        self.console = Console(self.path)
        self.assertEqual(self.get(self.endpoint),sent)
        self.assertEqual(self.get(self.endpoint.replace('/reply','/history')),[sent])
        self.assertEqual(self.get('/jobs?client=quay'),{'shift-call':1})

    def test_cli_demo_and_sqlite_retrieval(self):
        with patch('sys.stdout',new_callable=StringIO) as display:
            self.assertEqual(main(['--db',str(self.path),'demo']),0)
            demo = json.loads(display.getvalue())
        with patch('sys.stdout',new_callable=StringIO) as display:
            self.assertEqual(main(['--db',str(self.path),'probe','GET',self.endpoint]),0)
            separate = json.loads(display.getvalue())
        self.assertEqual(demo['client_read'],separate)
        self.assertEqual(separate['output']['slots'][1]['status'],'pad')
        self.assertEqual(separate['output']['slots'][2]['value'],6)

    def test_alignment_breakdown_comes_from_real_routing(self):
        data = self.post('/dispatch-groups',dict(self.fixture,limits={'generic':3,'harbor-specialist':3}))
        self.assertEqual(data['slots'],6)
        self.assertEqual(data['fill'],1/3)
        self.assertEqual(data['experts']['harbor-specialist']['batches'][0]['positions'],[0])
        self.assertEqual(self.post('/padding',self.fixture['input']),[[1,2]])
        clipped = self.post('/input-window?from=0&until=2',self.fixture['input'])
        self.assertEqual([row['position'] for row in clipped['tokens']],[0])

    def test_reply_slice_is_client_addressed_and_versioned(self):
        self.post('/publish',field_request(ready=False))
        self.post('/publish',field_request())
        path = '/reply/slice?client=quay&job=shift-call&from=0&until=2&revision=1'
        segment = self.get(path)
        self.assertEqual(segment['revision'],1)
        self.assertEqual([row['status'] for row in segment['positions']],['waiting','pad'])
        self.assertEqual(self.get(self.endpoint+'&revision=2')['output']['slots'][0]['value'],20)
        self.assertEqual(self.get(self.endpoint+'&revision=3',404)['key'],'shift-call')
        sample = self.post('/positions',{'client':'quay','job':'shift-call','positions':[2,0]})
        self.assertEqual([r['value'] for r in sample['selected']],[6,20])

    def test_correct_worker_signal_with_wrong_location_is_diagnostic_only(self):
        proof = self.post('/preview')['routing']['offered']
        proof.append({'position':1,'expert':'generic','value':6})
        response = self.post('/preview',dict(self.fixture,responses=proof))
        self.assertEqual(response['output']['extras'],[[1,'generic']])
        self.assertIsNone(response['output']['slots'][1]['value'])
        verified = self.post('/verify',dict(self.fixture,responses=proof))
        self.assertFalse(verified['equal'])
        self.assertEqual(verified['unsolicited'],[[1,'generic']])
        self.assertEqual(self.get(self.endpoint,404)['status'],'missing')

    def test_malformed_publication_leaves_no_history(self):
        invalid = deepcopy(self.fixture)
        invalid['input']['batches'][0]['rows'][0]['position'] = 5
        result = self.post('/publish',invalid,400)
        self.assertIn('position',result['detail'])
        self.assertEqual(self.get('/jobs?client=quay'),{})
        stable = self.post('/publish')
        self.assertEqual(stable['revision'],1)
        invalid_query = self.get(self.endpoint+'&revision=1&revision=2',400)
        self.assertEqual(invalid_query['status'],'invalid')
