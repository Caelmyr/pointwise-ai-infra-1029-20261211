from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harbormoe.console.routes import Console
from harbormoe.diagnostics.contracts import field_request
from harbormoe.tokens.service import packed, prepare


class TestWharfPath(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'worker-replies.db'
        self.desk = Console(self.path)
        self.body = field_request()
        self.query = 'client=quay&job=shift-call'

    def send(self, method, route, payload=None, expected=200):
        state, result = self.desk.act(method, route, {} if payload is None else payload)
        self.assertEqual(state, expected, result)
        return result

    def test_lossless_repartition_uses_same_assembled_coordinates(self):
        results = []
        original = prepare(self.body['input'])
        for size in (1, 2, 5):
            document = deepcopy(self.body)
            document['rule']['top_k'] = 2
            document['input'] = packed(original, size, 6)
            document['input']['batches'].reverse()
            for frame in document['input']['batches']:
                for ordinal, valid in enumerate(frame['valid']):
                    if valid == '0':
                        frame['rows'][ordinal] = {'position': 1, 'values': [999], 'gate': {'generic': 1e9}}
            response = self.send('POST', '/preview', document)
            self.assertEqual(response['summary']['counts'], {'pad': 1, 'ready': 2})
            results.append(response)
        self.assertEqual([item['identity'] for item in results], [results[0]['identity']] * 3)
        self.assertEqual(results[1]['routing']['desired'], results[2]['routing']['desired'])
        self.assertEqual(results[0]['output']['slots'][1]['value'], None)
        self.assertGreater(results[0]['output']['slots'][2]['value'], 6)

    def test_same_client_separate_jobs_can_publish_same_segment(self):
        first = self.send('POST', '/publish', self.body)
        second = self.send('POST', '/publish', dict(self.body, job='next-watch'))
        self.assertEqual(first['identity'], second['identity'])
        self.assertEqual(first['revision'], 1)
        self.assertEqual(second['revision'], 1)
        snapshot = self.send('POST', '/jobs/check', {'client': 'quay', 'known': {'shift-call': 1}})
        self.assertEqual(snapshot['jobs'], {'next-watch': {'last_seen': None, 'revision': 1}})
        self.desk = Console(self.path)
        old = self.send('GET', '/reply?' + self.query)
        self.assertEqual(old, first)
        latest = self.send('GET', '/reply?client=quay&job=next-watch')
        self.assertEqual(latest, second)

    def test_gate_boundary_and_available_expert_signals_are_separate(self):
        before = field_request(ready=False)
        inventory = self.send('POST', '/inventory-diff', dict(self.body, before=before['experts'], after=self.body['experts']))
        self.assertEqual(inventory['missing_before'], [[0,'harbor-specialist']])
        self.assertEqual(inventory['after']['harbor-specialist']['maximum'], 20)
        self.assertEqual(inventory['before']['generic']['minimum'], 6)
        delta = self.send('POST', '/compare', {'before': before, 'after': self.body})
        self.assertEqual(delta['gates']['added'], [])
        self.assertEqual(delta['gates']['removed'], [])
        self.assertEqual(delta['gates']['weight_changes'], [])
        self.assertEqual(delta['output']['differences'][0]['position'], 0)
        separate = self.send('POST', '/phase-compare', {'first': before, 'second': self.body, 'positions': [0, 1, 2]})
        self.assertEqual(separate['both_ready'], 1)
        self.assertEqual(separate['maximum_absolute_error'], 0)

    def test_fitted_expert_updates_signal_with_unchanged_gate_scores(self):
        sample = {
            'name': 'harbor-specialist', 'width': 1, 'axis': 0,
            'expert': self.body['experts']['harbor-specialist'],
            'reference': [{'input': [n], 'output': 9*n+1} for n in (0,2,3,4)],
        }
        fitted = self.send('POST', '/expert/calibrate', sample)
        self.assertAlmostEqual(fitted['model']['row'][0], 9)
        self.assertAlmostEqual(fitted['model']['bias'], 1)
        self.assertAlmostEqual(fitted['rmse'], 0)
        self.assertAlmostEqual(fitted['delta'], -1)
        updated = deepcopy(self.body)
        updated['experts']['harbor-specialist'] = fitted['model']
        before = self.send('POST', '/publish', self.body)
        after = self.send('POST', '/publish', updated)
        self.assertEqual(before['output']['slots'][2], after['output']['slots'][2])
        self.assertEqual(after['output']['slots'][0]['value'], 19)
        changes = self.send('GET', '/reply/diff?' + self.query + '&first=1&second=2')
        self.assertEqual([entry['position'] for entry in changes['positions']], [0])

    def test_waiting_pad_and_ready_slots_stay_distinct_in_surveys(self):
        self.send('POST', '/publish', field_request(ready=False))
        steps = self.send('GET', '/reply/timeline?' + self.query + '&position=0')
        self.assertEqual(steps[0]['state']['status'], 'waiting')
        complete = self.send('POST', '/publish', self.body)
        self.assertEqual(complete['output']['slots'][0]['status'], 'ready')
        slices = self.send('GET', '/reply/stability?' + self.query + '&from=0&until=3')
        self.assertFalse(slices['complete'])
        self.assertEqual(slices['observed'], [0,2])
        self.assertEqual(slices['changed'], [])
        check = self.send('GET', '/overview?' + self.query)
        self.assertEqual(check['states'], {'pad': 1, 'ready': 2})
        volume = self.send('POST', '/power', self.body)
        self.assertEqual(volume['signal_power'], (20**2+6**2)/2)
        self.assertEqual(volume['eligible'], 2)

    def test_transport_rejects_requested_address_outside_reply(self):
        self.send('POST', '/publish', self.body)
        request = {'client': 'quay', 'job': 'shift-call', 'positions': [0, 3]}
        reply = self.send('POST', '/positions', request, expected=400)
        self.assertIn('outside stored response', reply['detail'])
        lost = self.send('GET', '/reply?client=unregistered&job=shift-call', expected=404)
        self.assertEqual(lost['key'], 'shift-call')
        active = self.send('GET', '/reply?' + self.query)
        self.assertEqual(active['output']['slots'][2]['value'], 6)
        content = self.send('POST', '/tokens/lookup', {'input': self.body['input'], 'positions': [2,1]})
        self.assertEqual(content['retrieved'][0]['token']['values'], [3])
        self.assertIsNone(content['retrieved'][1]['token'])

    def test_per_expert_capacity_evaluates_gate_weight_not_packet_order(self):
        request = deepcopy(self.body)
        request['rule']['top_k'] = 2
        request['input']['batches'].reverse()
        result = self.send('POST', '/load', dict(request, capacities={'generic': 1, 'harbor-specialist': 1}))
        generic, specialist = result['allocation']
        self.assertEqual(generic['admitted'], [2])
        self.assertEqual(specialist['admitted'], [0])
        self.assertEqual(generic['over_capacity'], [0])
        self.assertEqual(specialist['over_capacity'], [2])
        projected = self.send('POST', '/router-compare', {'input': request['input'], 'first': None, 'second': request['rule']})
        self.assertEqual(projected['added'], [[0,'generic'],[2,'harbor-specialist']])
        self.assertEqual(projected['shared_fraction'], .5)
