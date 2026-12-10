from copy import deepcopy
from math import exp
import unittest

from harbormoe.diagnostics.contracts import field_request
from harbormoe.gates.service import compare, distribution, episode, load_breakdown, ranks, route, route_overlap, temperature_sweep, unselected_mass
from harbormoe.tokens.service import prepare


class TestGates(unittest.TestCase):
    def setUp(self):
        self.data = field_request()
        self.tokens = prepare(self.data['input'])

    def test_gate_weights_use_shifted_exponents(self):
        data = deepcopy(self.data['input'])
        data['batches'][0]['rows'][0]['gate'] = {'generic':1e9-1,'harbor-specialist':1e9}
        grants = route(prepare(data),{'top_k':2})
        first,second = grants[:2]
        self.assertAlmostEqual(first.weight,1/(1+exp(-1)))
        self.assertEqual(first.expert,'harbor-specialist')
        self.assertAlmostEqual(first.weight+second.weight,1)
        self.assertEqual(first.position,0)
        self.assertEqual(second.position,0)

    def test_ties_use_expert_identity(self):
        data = deepcopy(self.data['input'])
        data['batches'][0]['rows'][0]['gate'] = {'harbor-specialist':3,'generic':3}
        first = route(prepare(data))[0]
        self.assertEqual(first.expert,'generic')
        self.assertEqual(first.weight,1)
        data['batches'].reverse()
        self.assertEqual(route(prepare(data))[0],first)

    def test_rank_count_and_missing_gate_mass(self):
        choices = ranks(self.tokens,{'top_k':1})
        self.assertEqual(choices[0],{'position':0,'selected':['harbor-specialist'],'remaining':['generic'],'border_gap':2.0})
        tail = unselected_mass(self.tokens,None)
        self.assertAlmostEqual(tail[0]['excluded_weight'],1/(1+exp(2)))
        self.assertAlmostEqual(tail[0]['excluded_weight'],tail[1]['excluded_weight'])
        self.assertEqual(unselected_mass(self.tokens,{'top_k':2})[0]['excluded_weight'],0)

    def test_distribution_sums_are_invariant_to_rank_width(self):
        first = route(self.tokens,None)
        second = route(self.tokens,{'top_k':2})
        result = distribution(second)
        self.assertEqual([item['assignments'] for item in result],[2,2])
        self.assertAlmostEqual(sum(item['total_weight'] for item in result),2)
        diff = compare(first,second)
        self.assertEqual(diff['added'],[[0,'generic'],[2,'harbor-specialist']])
        self.assertEqual(len(diff['weight_changes']),2)
        self.assertAlmostEqual(route_overlap(self.tokens,None,{'top_k':2})['shared_fraction'],.5)

    def test_temperature_and_availability_separate_numeric_states(self):
        trials = temperature_sweep(self.tokens,[{'top_k':2,'temperature':1},{'top_k':2,'temperature':3}])
        self.assertGreater(trials[0]['strongest'],trials[1]['strongest'])
        self.assertEqual(trials[1]['distribution'][0]['assignments'],2)
        observed = episode(route(self.tokens),{'generic':True,'harbor-specialist':False})
        self.assertFalse(observed[1]['available'])
        self.assertEqual(observed[1]['ready_mass'],0)
        self.assertEqual(observed[1]['requested_mass'],1)

    def test_capacity_matches_actual_slot_addresses(self):
        plan = load_breakdown(self.tokens,{'top_k':2},{'generic':1,'harbor-specialist':0})
        self.assertEqual(plan[0]['admitted'],[2])
        self.assertEqual(plan[0]['over_capacity'],[0])
        self.assertAlmostEqual(plan[0]['lost_weight'],1/(1+exp(2)))
        self.assertEqual(plan[1]['admitted'],[])
        self.assertEqual(plan[1]['over_capacity'],[0,2])
        self.assertAlmostEqual(plan[1]['lost_weight'],1)

    def test_invalid_router_configuration(self):
        for settings in ({'top_k':0},{'top_k':True},{'temperature':0},'cold'):
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                route(self.tokens,settings)
        with self.assertRaises(ValueError):
            temperature_sweep(self.tokens,[])
