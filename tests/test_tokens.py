from copy import deepcopy
import unittest

from harbormoe.diagnostics.contracts import field_request, synthetic
from harbormoe.tokens.service import active_ranges, changes, packed, padding_ranges, prepare, profile, remap, window


class TestTokens(unittest.TestCase):
    def setUp(self):
        self.capture = field_request()['input']

    def test_padding_is_ignored_before_parsing(self):
        for group in self.capture['batches']:
            for i,bit in enumerate(group['valid']):
                if bit=='0':
                    group['rows'][i] = {'position':0,'values':[float('inf')],'gate':['bad']}
        parsed = prepare(self.capture)
        self.assertEqual(parsed.document(),{'segment':'quay-speech','length':3,'width':1,'active':[0,2],'slots':8})
        self.assertEqual([row.values for row in parsed.tokens],[(2.0,),(3.0,)])
        self.assertEqual(active_ranges(parsed),[[0,1],[2,3]])
        self.assertEqual(padding_ranges(parsed),[[1,2]])

    def test_alignment_keeps_final_nondivisible_group(self):
        field,_ = synthetic(15,41)
        data = packed(field,5,4)
        groups = data['batches']
        self.assertEqual([len(item['valid']) for item in groups],[8,8,4])
        self.assertEqual([item['valid'].count('1') for item in groups],[5,5,4])
        replay = prepare(data)
        self.assertEqual(replay.tokens,field.tokens)
        self.assertEqual(replay.physical,20)
        self.assertEqual(replay.length,15)

    def test_absolute_positions_survive_reversed_packets(self):
        reference = prepare(self.capture)
        self.capture['batches'].reverse()
        decoded = prepare(self.capture)
        self.assertEqual(decoded,reference)
        self.assertEqual(window(decoded,1,3)['tokens'][0]['position'],2)
        self.assertEqual(window(decoded,1,2)['tokens'],[])
        self.assertEqual([row['active'] for row in remap(decoded,[2,1,0,2])['retrieved']],[True,False,True,True])

    def test_duplicate_and_conflicting_tokens(self):
        additional = deepcopy(self.capture['batches'][0])
        self.capture['batches'].append(additional)
        self.assertEqual(len(prepare(self.capture).tokens),2)
        additional['rows'][0]['values'][0] = 15
        with self.assertRaisesRegex(ValueError,'conflicting token'):
            prepare(self.capture)

    def test_sparse_diff_merges_changes_by_same_position(self):
        before = prepare(self.capture)
        other = deepcopy(self.capture)
        other['batches'][0]['rows'][0]['gate']['generic'] = 4
        other['batches'][1]['rows'][0]['values'][0] = -8
        after = prepare(other)
        result = changes(before,after)
        self.assertEqual(result,{'removed':[],'added':[],'vector_changed':[2],'gate_changed':[0]})
        other['batches'][0]['valid'] = '0000'
        self.assertEqual(changes(before,prepare(other))['removed'],[0])

    def test_total_mask_has_explicit_empty_ranges(self):
        for group in self.capture['batches']:
            group['valid'] = '0000'
        parsed = prepare(self.capture)
        self.assertEqual(parsed.tokens,())
        self.assertEqual(padding_ranges(parsed),[[0,3]])
        self.assertEqual(profile(parsed)['candidates'],{})
        self.assertEqual(profile(parsed)['padded_positions'],3)

    def test_bad_absolute_positions_and_dimensions(self):
        for update in ({'position':True},{'position':3},{'gate':{}},{'values':[1,2]}):
            with self.subTest(update=update):
                value = deepcopy(self.capture)
                value['batches'][0]['rows'][0].update(update)
                with self.assertRaises(ValueError):
                    prepare(value)
        with self.assertRaises(ValueError):
            window(prepare(self.capture),1,1)
