from copy import deepcopy
from math import exp
import unittest

from harbormoe.diagnostics.contracts import field_request
from harbormoe.scatter.service import compare_aligned_group, comparison, compose, energy_budget, gate_report, missing_spans, preview, weighted_terms


class TestScatter(unittest.TestCase):
    def test_weighted_expert_output_uses_pair_addresses(self):
        data = field_request(k=2)
        result = preview(data)
        slots = result['output']['slots']
        self.assertAlmostEqual(slots[0]['value'],(20+4*exp(-2))/(1+exp(-2)))
        self.assertAlmostEqual(slots[2]['value'],(6+30*exp(-2))/(1+exp(-2)))
        self.assertEqual(slots[1]['status'],'pad')
        self.assertIsNone(slots[1]['value'])
        self.assertEqual(slots[2]['contributors'],['generic','harbor-specialist'])

    def test_offline_route_blocks_only_the_affected_token(self):
        value = preview(field_request(ready=False))
        slots = value['output']['slots']
        self.assertEqual([row['status'] for row in slots],['waiting','pad','ready'])
        self.assertEqual(slots[0]['waiting'],['harbor-specialist'])
        self.assertEqual(slots[2]['value'],6)
        self.assertEqual(value['summary']['mean_ready'],6)
        self.assertEqual(value['routing']['unavailable'],[[0,'harbor-specialist']])

    def test_out_of_order_worker_replies_scatter_deterministically(self):
        input_ = field_request(k=2)
        baseline = preview(input_)
        reversed_answers = list(reversed(baseline['routing']['offered']))
        supplied = preview(dict(input_,responses=reversed_answers))
        self.assertEqual(supplied['identity'],baseline['identity'])
        self.assertEqual(supplied['output'],baseline['output'])
        self.assertEqual(supplied['summary'],baseline['summary'])
        self.assertIsNone(supplied['routing']['unavailable'])

    def test_unsolicited_responses_stay_out_of_values(self):
        payload = field_request()
        payload['responses'] = preview(payload)['routing']['offered'] + [
            {'position':1,'expert':'generic','value':900},
            {'position':0,'expert':'generic','value':800},
        ]
        output = preview(payload)
        self.assertEqual(output['output']['extras'],[[0,'generic'],[1,'generic']])
        self.assertEqual(output['output']['slots'][0]['value'],20)
        self.assertIsNone(output['output']['slots'][1]['value'])
        self.assertEqual(output['summary']['extra_responses'],2)

    def test_scatter_comparison_identifies_single_recovered_position(self):
        before,_ = compose(field_request(ready=False))
        after,_ = compose(field_request())
        result = comparison(before,after)
        self.assertEqual([record['position'] for record in result['differences']],[0])
        self.assertFalse(result['identical'])
        chosen = compare_aligned_group(field_request(ready=False),field_request(),[0,1,2])
        self.assertEqual(chosen['both_ready'],1)
        self.assertEqual(chosen['mean_delta'],0)
        self.assertEqual(chosen['coverage_changes'],[{'position':0,'before':'waiting','after':'ready'}])

    def test_weighted_term_trace_and_missing_ranges(self):
        report = weighted_terms(field_request(ready=False))
        self.assertEqual(report['terms'][0]['terms'][0]['expert'],'harbor-specialist')
        self.assertIsNone(report['terms'][0]['terms'][0]['applied'])
        self.assertEqual(report['terms'][2]['terms'][0]['applied'],6)
        self.assertEqual(gate_report(field_request())[0]['border_gap'],2)
        spread = missing_spans(field_request(ready=False))
        self.assertEqual([row['status'] for row in spread],['waiting','pad','ready'])

    def test_empty_input_never_produces_numeric_signal(self):
        request = field_request()
        for block in request['input']['batches']:
            block['valid'] = '0000'
        powered = energy_budget(request)
        self.assertEqual(powered,{'signal_power':None,'abs_peak':None,'eligible':0,'reply_count':0})
        self.assertEqual(preview(request)['summary']['counts'],{'pad':3})
        sample = deepcopy(request)
        sample['input']['length'] = 4
        with self.assertRaisesRegex(ValueError,'shape changed'):
            compare_aligned_group(request,sample,[])
