import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harbormoe.console.routes import Console
from harbormoe.scatter.service import preview

FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding='utf-8'))


class DeskCase(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'desk.db'
        self.console = Console(self.path)
        self.complete = load('complete.json')
        self.single = load('single-pack.json')
        self.incident = load('incident.json')
        self.query = 'client=quay&job=shift-call'

    def call(self, method, route, payload=None, expected=200):
        status, result = self.console.act(method, route, {} if payload is None else payload)
        self.assertEqual(status, expected, result)
        return result

    def reopen(self):
        """Simulate a process restart against the same durable store."""

        self.console = Console(self.path)

    def expected_offers(self, payload):
        return preview(payload)['routing']['offered']

    # ---- equivalence across ingestion shapes ---------------------------

    def test_batched_single_piece_reverse_and_dirty_padding_share_dispatch_and_output(self):
        batched = self.expected_offers(self.complete)
        packed = self.expected_offers(self.single)
        self.assertEqual(batched, packed)

        references = []
        # 1. batched microbatches, packet per expert return
        self.call('POST', '/desk/open', self.complete)
        for response in batched:
            self.call('POST', '/desk/packet',
                      {'client': 'quay', 'job': 'shift-call', 'responses': [response]})
        references.append(self.call('GET', '/desk/identity?' + self.query, {})['identity'])

        # 2. single physical packet carrying both active rows
        self.console = Console(Path(self.temp.name) / 'second.db')
        self.call('POST', '/desk/open', self.single)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call', 'responses': packed})
        references.append(self.call('GET', '/desk/identity?' + self.query, {})['identity'])

        # 3. deliberately reversed receipt order
        self.console = Console(Path(self.temp.name) / 'third.db')
        self.call('POST', '/desk/open', self.complete)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call', 'responses': list(reversed(batched))})
        references.append(self.call('GET', '/desk/identity?' + self.query, {})['identity'])

        # 4. dirty padding slots plus a packet aimed at the padded logical position
        dirty = json.loads(json.dumps(self.complete))
        for batch in dirty['input']['batches']:
            for ordinal, bit in enumerate(batch['valid']):
                if bit == '0':
                    batch['rows'][ordinal] = {
                        'position': 1, 'values': [float('inf')],
                        'gate': {'generic': 1e9, 'harbor-specialist': -1e9},
                    }
        self.console = Console(Path(self.temp.name) / 'fourth.db')
        opened = self.call('POST', '/desk/open', dirty)
        self.assertEqual(opened['state']['counts'], {'pad': 1, 'ready': 2})
        junk = [{'position': 1, 'expert': 'generic', 'value': 999}]
        packet = self.call('POST', '/desk/packet',
                           {'client': 'quay', 'job': 'shift-call',
                            'responses': batched + junk})
        self.assertEqual(packet['padding_rejected'], [[1, 'generic']])
        references.append(self.call('GET', '/desk/identity?' + self.query, {})['identity'])

        self.assertEqual(len(set(references)), 1)
        slots = self.call('GET', '/desk/identity?' + self.query, {})['slots']
        self.assertEqual([slot['position'] for slot in slots], [0, 1, 2])
        self.assertEqual(slots[0]['value'], 20.0)
        self.assertEqual(slots[1]['status'], 'pad')
        self.assertIsNone(slots[1]['value'])
        self.assertEqual(slots[2]['value'], 6.0)

    def test_duplicate_receipts_are_stable_and_conflicts_cannot_replace_valid_replies(self):
        offers = self.expected_offers(self.complete)
        self.call('POST', '/desk/open', self.complete)
        first = self.call('POST', '/desk/packet',
                          {'client': 'quay', 'job': 'shift-call', 'responses': offers})
        identity = self.call('GET', '/desk/identity?' + self.query, {})['identity']
        # identical resend: every row deduplicated, numerics unchanged
        again = self.call('POST', '/desk/packet',
                          {'client': 'quay', 'job': 'shift-call', 'responses': offers})
        self.assertEqual(len(again['duplicates']), 2)
        self.assertEqual(again['accepted'], 0)
        self.assertEqual(self.call('GET', '/desk/identity?' + self.query, {})['identity'], identity)
        # conflicting values at the same request position and dispatch are refused
        tampered = [dict(row, value=row['value'] + 1) for row in offers]
        rejected = self.call('POST', '/desk/packet',
                             {'client': 'quay', 'job': 'shift-call', 'responses': tampered})
        self.assertEqual(len(rejected['conflicts']), 2)
        self.assertEqual(rejected['conflicts'][0]['kept'], rejected['conflicts'][0]['rejected'] - 1)
        self.assertEqual(self.call('GET', '/desk/identity?' + self.query, {})['identity'], identity)

    def test_waiting_ready_and_padding_are_distinct_states(self):
        self.call('POST', '/desk/open', self.incident)
        state = self.call('GET', '/desk/state?' + self.query, {})
        statuses = {slot['position']: slot['status'] for slot in state['slots']}
        self.assertEqual(statuses, {0: 'waiting', 1: 'pad', 2: 'ready'})
        self.assertIsNone(state['slots'][0]['value'])
        self.assertEqual(state['slots'][2]['value'], 6.0)

    # ---- deadline: fallback policy --------------------------------------

    def test_fallback_deadline_adopts_backup_and_freezes_it_against_late_preferred(self):
        self.call('POST', '/desk/open', self.incident)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call',
                   'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]})
        first = self.call('POST', '/desk/deadline',
                          {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.assertEqual(first['revision'], 1)
        self.assertTrue(first['created'])
        slots = first['output']['slots']
        self.assertEqual(slots[0]['status'], 'fallback')
        self.assertEqual(slots[0]['value'], 4.0)
        self.assertEqual(slots[0]['attribution'],
                         {'source': 'fallback', 'expert': 'generic',
                          'preferred_missing': ['harbor-specialist']})
        self.assertEqual(slots[2]['value'], 6.0)
        self.assertEqual(slots[2]['attribution']['source'], 'preferred')

        # resending the same delivery reads back the original revision
        repeated = self.call('POST', '/desk/deadline',
                             {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.assertEqual(repeated['revision'], 1)
        self.assertFalse(repeated['created'])

        # preferred expert recovers; its late 20 cannot take over the adopted 4
        self.call('POST', '/desk/open', self.complete)
        second = self.call('POST', '/desk/deadline',
                           {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.assertEqual(second['revision'], 2)
        self.assertTrue(second['created'])
        self.assertEqual(second['output']['slots'][0]['value'], 4.0)
        self.assertEqual(second['output']['slots'][0]['status'], 'fallback')
        # the late preferred result remains in the ledger but is an unused extra
        self.assertIn([0, 'harbor-specialist'], second['output']['extras'])
        client_read = self.call('GET', '/reply?' + self.query, {})
        self.assertEqual(client_read['output']['slots'][0]['value'], 4.0)

    def test_complete_request_always_uses_contract_preferred_outputs(self):
        self.call('POST', '/desk/open', self.complete)
        delivery = self.call('POST', '/desk/deadline',
                             {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        values = {slot['position']: slot['value'] for slot in delivery['output']['slots']}
        self.assertEqual(values, {0: 20.0, 1: None, 2: 6.0})
        self.assertTrue(all(slot['attribution'] is None or slot['attribution']['source'] == 'preferred'
                            for slot in delivery['output']['slots']))

    # ---- deadline: hold policy and continuation -------------------------

    def test_hold_deadline_delivers_others_and_continues_with_preferred_later(self):
        self.call('POST', '/desk/open', self.incident)
        first = self.call('POST', '/desk/deadline',
                          {'client': 'quay', 'job': 'shift-call', 'policy': 'hold'})
        self.assertEqual(first['output']['slots'][0]['status'], 'waiting')
        self.assertEqual(first['output']['slots'][2]['value'], 6.0)
        self.call('POST', '/desk/open', self.complete)
        second = self.call('POST', '/desk/deadline',
                           {'client': 'quay', 'job': 'shift-call', 'policy': 'hold'})
        self.assertEqual(second['revision'], 2)
        self.assertEqual(second['output']['slots'][0]['value'], 20.0)
        self.assertEqual(second['output']['slots'][0]['attribution']['source'], 'preferred')
        claims = self.call('GET', '/desk/claims?' + self.query, {})['claims']
        self.assertEqual([(row['position'], row['revision']) for row in claims], [(0, 2), (2, 1)])

    def test_invalid_policy_is_rejected(self):
        self.call('POST', '/desk/open', self.incident)
        result = self.call('POST', '/desk/deadline',
                           {'client': 'quay', 'job': 'shift-call', 'policy': 'wait-more'},
                           expected=400)
        self.assertIn('policy', result['detail'])

    def test_fallback_uses_available_preferred_expert_before_backups(self):
        payload = json.loads(json.dumps(self.incident))
        payload['rule'] = {'top_k': 2}
        self.call('POST', '/desk/open', payload)
        delivery = self.call('POST', '/desk/deadline',
                             {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        slot = delivery['output']['slots'][0]
        # generic is a top-k preferred expert at position 0 and its reply is already in
        self.assertEqual(slot['status'], 'ready')
        self.assertEqual(slot['value'], 4.0)
        self.assertEqual(slot['attribution']['expert'], 'generic')
        self.assertEqual(slot['attribution']['preferred_missing'], ['harbor-specialist'])

    def test_backup_selection_follows_gate_ranking_when_all_preferred_are_absent(self):
        payload = json.loads(json.dumps(self.incident))
        payload['rule'] = {'top_k': 2}
        for batch in payload['input']['batches']:
            for row in batch['rows']:
                if row is not None:
                    row['gate']['pier'] = 2.5
        payload['experts']['pier'] = {'row': [5], 'online': False}
        self.call('POST', '/desk/open', payload)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call',
                   'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]})
        delivery = self.call('POST', '/desk/deadline',
                             {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        slot = delivery['output']['slots'][0]
        self.assertEqual(slot['status'], 'fallback')
        self.assertEqual(slot['value'], 4.0)
        self.assertEqual(slot['attribution']['expert'], 'generic')
        self.assertEqual(slot['attribution']['preferred_missing'],
                         ['harbor-specialist', 'pier'])

    def test_fallback_without_any_usable_expert_keeps_position_waiting(self):
        payload = json.loads(json.dumps(self.incident))
        payload['experts']['generic']['online'] = False
        self.call('POST', '/desk/open', payload)
        delivery = self.call('POST', '/desk/deadline',
                             {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.assertEqual(delivery['output']['slots'][0]['status'], 'waiting')
        self.assertEqual(delivery['output']['slots'][2]['status'], 'waiting')
        held = self.call('POST', '/desk/deadline',
                         {'client': 'quay', 'job': 'shift-call', 'policy': 'hold'})
        self.assertEqual(held['created'], False)

    # ---- restart, isolation and continuation scope ----------------------

    def test_restart_keeps_confirmation_and_isolates_late_results_to_undelivered_positions(self):
        self.call('POST', '/desk/open', self.incident)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call',
                   'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]})
        self.call('POST', '/desk/deadline',
                  {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.reopen()

        # identical delivery resend after restart reads back revision 1, never a new version
        again = self.call('POST', '/desk/deadline',
                          {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.assertEqual((again['revision'], again['created']), (1, False))

        # late, mathematically correct preferred reply touches a delivered position
        late = self.call('POST', '/desk/packet',
                         {'client': 'quay', 'job': 'shift-call',
                          'responses': [
                              {'position': 0, 'expert': 'harbor-specialist', 'value': 20},
                              {'position': 1, 'expert': 'generic', 'value': 99},
                          ]})
        self.assertEqual(late['accepted'], 1)
        self.assertEqual(late['padding_rejected'], [[1, 'generic']])
        reply = self.call('GET', '/reply?' + self.query, {})
        self.assertEqual(reply['output']['slots'][0]['value'], 4.0)
        self.assertEqual(reply['output']['slots'][1]['status'], 'pad')
        self.assertIsNone(reply['output']['slots'][1]['value'])

        # historical confirmation still shows the first delivery; current state shows arrival
        historical = self.call('GET', '/reply?' + self.query + '&revision=1', {})
        self.assertEqual(historical['identity'], reply['identity'])
        state = self.call('GET', '/desk/state?' + self.query, {})
        ledger = {(slot['position'], expert)
                  for slot in state['slots'] for expert in slot['contributors']}
        self.assertIn((0, 'harbor-specialist'), ledger)
        self.assertEqual(state['delivered_positions'], [0, 2])

        timeline = self.call('GET', '/reply/timeline?' + self.query + '&position=0', {})
        self.assertEqual([row['revision'] for row in timeline], [1])
        self.assertEqual(timeline[0]['state']['value'], 4.0)

    def test_dispatch_fingerprint_is_immutable_for_a_request(self):
        self.call('POST', '/desk/open', self.incident)
        changed = json.loads(json.dumps(self.incident))
        changed['input']['batches'][0]['rows'][0]['gate']['generic'] = 9.0
        result = self.call('POST', '/desk/open', changed, expected=400)
        self.assertIn('fixed dispatch', result['detail'])

    def test_packet_before_open_is_missing_not_silently_created(self):
        result = self.call('POST', '/desk/packet',
                           {'client': 'quay', 'job': 'shift-call',
                            'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]},
                           expected=404)
        self.assertEqual(result['status'], 'missing')

    def test_client_jobs_are_isolated(self):
        other = dict(self.complete, client='ferry', job='shift-call')
        self.call('POST', '/desk/open', self.complete)
        self.call('POST', '/desk/deadline',
                  {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        self.call('POST', '/desk/open', other)
        self.call('POST', '/desk/deadline',
                  {'client': 'ferry', 'job': 'shift-call', 'policy': 'fallback'})
        quay = self.call('GET', '/reply?client=quay&job=shift-call', {})
        ferry = self.call('GET', '/reply?client=ferry&job=shift-call', {})
        self.assertEqual(quay['revision'], ferry['revision'])
        self.assertEqual(quay['identity'], ferry['identity'])
        missing = self.call('GET', '/desk/state?client=ferry&job=unknown', {}, expected=404)
        self.assertEqual(missing['status'], 'missing')

    def test_slice_and_positions_read_never_compress_padding_into_logical_slots(self):
        self.call('POST', '/desk/open', self.incident)
        self.call('POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call',
                   'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]})
        self.call('POST', '/desk/deadline',
                  {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
        page = self.call('GET', '/reply/slice?' + self.query + '&from=0&until=3', {})
        self.assertEqual([row['position'] for row in page['positions']], [0, 1, 2])
        self.assertEqual(page['positions'][1]['status'], 'pad')
        selected = self.call('POST', '/positions',
                             {'client': 'quay', 'job': 'shift-call', 'positions': [2, 1, 0]})
        self.assertEqual([row['position'] for row in selected['selected']], [2, 1, 0])
        self.assertEqual([row['value'] for row in selected['selected']], [6.0, None, 4.0])


if __name__ == '__main__':
    unittest.main()
