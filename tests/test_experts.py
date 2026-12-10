from copy import deepcopy
from math import isfinite
import unittest

from harbormoe.diagnostics.contracts import field_request
from harbormoe.experts.service import calibrate, calculate, check_returns, expert_work, read_all, receive, refit_report, report
from harbormoe.gates.service import route
from harbormoe.tokens.service import prepare


class TestExperts(unittest.TestCase):
    def setUp(self):
        self.data = field_request()
        self.segment = prepare(self.data['input'])
        self.grants = route(self.segment)
        self.catalog = self.data['experts']

    def test_real_expert_outputs_attach_to_granted_positions(self):
        answers,missing = calculate(self.segment,self.grants,self.catalog)
        self.assertEqual(missing,())
        self.assertEqual([answer.route for answer in answers],[(0,'harbor-specialist'),(2,'generic')])
        self.assertEqual([answer.signal for answer in answers],[20,6])
        self.assertEqual([row['grants'] for row in report(self.grants,self.catalog,1)],[1,1])

    def test_unavailable_expert_leaves_expected_missing_route(self):
        self.catalog['harbor-specialist']['online'] = False
        answers,missing = calculate(self.segment,self.grants,self.catalog)
        self.assertEqual([answer.signal for answer in answers],[6])
        self.assertEqual(missing,((0,'harbor-specialist'),))
        state = report(self.grants,self.catalog,1)
        self.assertFalse(state[-1]['available'])
        self.assertTrue(state[0]['available'])

    def test_repeated_receipt_deduplicates_by_expert_and_position(self):
        answer = {'position':2,'expert':'generic','value':6}
        stored = receive([answer,answer,dict(answer,expert='harbor-specialist')],self.segment)
        self.assertEqual(len(stored),2)
        self.assertEqual(stored[0].name,'generic')
        with self.assertRaisesRegex(ValueError,'conflicting expert'):
            receive([answer,dict(answer,value=7)],self.segment)
        with self.assertRaisesRegex(ValueError,'response value'):
            receive([dict(answer,value=float('nan'))],self.segment)

    def test_refit_reports_activation_change_without_new_weights(self):
        next_catalog = deepcopy(self.catalog)
        next_catalog['harbor-specialist']['online'] = False
        compared = refit_report(self.segment,self.grants,self.catalog,next_catalog)
        self.assertEqual(compared['after']['generic']['mean'],6)
        self.assertNotIn('harbor-specialist',compared['after'])
        self.assertEqual(compared['models']['changes'][0]['coefficient_delta'],[0])
        self.assertTrue(compared['models']['changes'][0]['online_changed'])
        self.assertEqual(compared['missing_after'],[[0,'harbor-specialist']])

    def test_return_audit_flags_numeric_and_address_errors(self):
        received = [{'position':2,'expert':'generic','value':6.01},{'position':1,'expert':'generic','value':2}]
        result = check_returns(self.segment,self.grants,self.catalog,received)
        self.assertEqual(result['missing'],[[0,'harbor-specialist']])
        self.assertEqual(result['unsolicited'],[[1,'generic']])
        self.assertEqual(result['deviations'][0]['expected'],6)
        self.assertFalse(result['equal'])
        accepted = check_returns(self.segment,self.grants,self.catalog,received,0.02)
        self.assertEqual(accepted['deviations'],[])
        self.assertFalse(accepted['equal'])

    def test_constant_probe_fit_has_finite_parameters(self):
        measurements = [{'input':[2],'output':7},{'input':[2],'output':7}]
        fit = calibrate('generic',self.catalog['generic'],1,measurements,0)
        self.assertEqual(fit['model']['row'],[2.0])
        self.assertEqual(fit['model']['bias'],3.0)
        self.assertTrue(isfinite(fit['rmse']))
        self.assertEqual(fit['rmse'],0)
        with self.assertRaises(ValueError):
            read_all({'generic':{'row':[2,3]}},1)

    def test_expert_local_batches_keep_absolute_indices(self):
        planned = expert_work(self.segment,self.grants,{'generic':2,'harbor-specialist':3})
        self.assertEqual(planned['generic']['batches'][0]['positions'],[2])
        self.assertEqual(planned['generic']['batches'][0]['features'],[[3.0]])
        self.assertEqual(planned['harbor-specialist']['batches'][0]['unused'],2)
        self.assertEqual(planned['harbor-specialist']['batches'][0]['weights'],[1])
        with self.assertRaisesRegex(ValueError,'missing a batch limit'):
            expert_work(self.segment,self.grants,{'generic':1})
