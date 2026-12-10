from copy import deepcopy
import unittest

from harbormoe.diagnostics.contracts import field_request, synthetic
from harbormoe.diagnostics.service import batch_dispatch, benchmark, before_after, compare_inventory, distribution_sweep, layout_compare, load_projection, offline_effects, padding_stats, recheck, replay, sweep
from harbormoe.scatter.service import preview


class TestDiagnostics(unittest.TestCase):
    def test_replay_shuffles_experts_and_input_micropacks(self):
        checked = replay(89,77,9)
        self.assertTrue(checked['equal'])
        self.assertEqual(checked['passes'],9)
        self.assertEqual(checked['errors'],[])
        self.assertEqual(replay(89,77,9),checked)
        self.assertNotEqual(synthetic(12,77),synthetic(12,78))

    def test_measure_uses_real_workload_and_reports_p95(self):
        row = benchmark(41,90,3)
        self.assertEqual(row['positions'],41)
        self.assertEqual(row['passes'],3)
        self.assertGreater(row['positions_per_second'],0)
        self.assertGreater(row['p95_ms'],0)
        self.assertGreater(row['peak_bytes'],0)
        self.assertEqual(row['last']['available'],37)
        expanded = sweep(19,24,2)
        self.assertEqual(expanded['long']['positions'],38)
        self.assertGreater(expanded['peak_ratio'],0)

    def test_responses_can_be_verified_after_reordering(self):
        payload = field_request()
        values = preview(payload)['routing']['offered']
        good = recheck(dict(payload,responses=values[::-1]))
        self.assertTrue(good['equal'])
        self.assertEqual(good['missing'],[])
        tampered = deepcopy(values)
        tampered[0]['value'] += 1
        wrong = recheck(dict(payload,responses=tampered))
        self.assertFalse(wrong['equal'])
        self.assertEqual(wrong['deviations'][0]['route'],[0,'harbor-specialist'])

    def test_input_diff_tracks_shape_and_order(self):
        a,b = (field_request()['input'] for _ in range(2))
        b['batches'].reverse()
        updates = layout_compare({'before':a,'after':b})
        self.assertEqual(updates['before'],updates['after'])
        self.assertTrue(all(not delta for delta in updates['changes'].values()))
        stats = padding_stats(b)
        self.assertEqual(stats['fill_ratio'],2/3)
        self.assertEqual(stats['wire_utilization'],1/4)

    def test_cut_only_one_expert_and_hold_other_addresses(self):
        a,b = field_request(),field_request(ready=False)
        before = before_after({'before':a,'after':b})
        self.assertTrue(all(not part for part in before['gates'].values()))
        self.assertEqual([row['position'] for row in before['output']['differences']],[0])
        output = offline_effects(dict(a,affected=['generic','harbor-specialist']))
        self.assertEqual([entry['coverage'][0]['position'] for entry in output],[2,0])
        inventory = compare_inventory(dict(a,before=a['experts'],after=b['experts']))
        self.assertEqual(inventory['missing_after'],[[0,'harbor-specialist']])

    def test_use_one_packet_per_expert_and_report_real_padding(self):
        data = field_request(k=2)
        jobs = batch_dispatch(dict(data,limits={'generic':3,'harbor-specialist':1}))
        self.assertEqual(jobs['slots'],5)
        self.assertEqual(jobs['fill'],0.8)
        batch = jobs['experts']['generic']['batches'][0]
        self.assertEqual(batch['positions'],[0,2])
        self.assertEqual(batch['features'],[[2.0],[3.0]])
        self.assertEqual(batch['unused'],1)

    def test_admission_load_and_temperature_diagnostics_do_not_write(self):
        data = field_request(k=2)
        forecast = load_projection(dict(data,capacities={'generic':1,'harbor-specialist':1}))
        self.assertEqual(forecast['allocation'][0]['admitted'],[2])
        self.assertEqual(forecast['gate_tail'][0]['excluded_weight'],0)
        curve = distribution_sweep(dict(data,rules=[None,{'top_k':2}]))
        self.assertEqual(curve['segment'],'quay-speech')
        self.assertEqual(curve['trials'][0]['top_k'],1)
        self.assertEqual(curve['trials'][1]['top_k'],2)
        self.assertGreater(curve['trials'][0]['strongest'],curve['trials'][1]['strongest'])
