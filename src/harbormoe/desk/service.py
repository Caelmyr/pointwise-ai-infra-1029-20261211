from ..tokens.contracts import coordinate, index, label
from . import engine
from .contracts import FALLBACK, PACKET, POLICIES
from .store import DeskStore


class Desk:
    """Stateful duty desk for one request's backfill, deadline and continuation."""

    def __init__(self, database):
        self.store = DeskStore(database)

    # ---- session lifecycle ---------------------------------------------

    def open(self, payload):
        client = label(payload.get('client'), 'client')
        job = label(payload.get('job'), 'job')
        plan = engine.build_plan(client, job, payload)
        existing = self.store.load_session(client, job)
        if existing is not None:
            saved, ledger, sequence = existing
            if saved.fingerprint != plan.fingerprint:
                raise ValueError('request dispatch changed; a duty desk keeps one fixed dispatch')
            plan = saved
        else:
            ledger, sequence = {}, 0
        # Re-running the request reconciles local expert availability (e.g. recovery).
        produced = engine.local_responses(plan, payload)
        ledger, duplicates, conflicts, padding = engine.merge_ledger(ledger, produced, plan.active)
        self.store.save_session(plan, ledger, sequence)
        return {
            'client': client,
            'job': job,
            'fingerprint': plan.fingerprint,
            'reopened': existing is not None,
            'local_responses': produced,
            'duplicates': duplicates,
            'conflicts': conflicts,
            'padding_rejected': padding,
            'state': self.state_view(plan, ledger),
        }

    # ---- incremental expert packets ------------------------------------

    def packet(self, payload):
        client = label(payload.get('client'), 'client')
        job = label(payload.get('job'), 'job')
        plan, ledger, sequence = self._session(client, job)
        rows = parse_packet_rows(payload.get('responses', []), plan)
        ledger, duplicates, conflicts, padding = engine.merge_ledger(ledger, rows, plan.active)
        sequence = self.store.next_sequence(sequence, len(rows))
        self.store.save_session(plan, ledger, sequence)
        return {
            'client': client,
            'job': job,
            'sequence': sequence,
            'accepted': len(rows) - len(duplicates) - len(conflicts) - len(padding),
            'duplicates': duplicates,
            'conflicts': conflicts,
            'padding_rejected': padding,
            'state': self.state_view(plan, ledger),
        }

    # ---- deadline delivery ---------------------------------------------

    def deadline(self, payload):
        client = label(payload.get('client'), 'client')
        job = label(payload.get('job'), 'job')
        policy = payload.get('policy', FALLBACK)
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {', '.join(POLICIES)}")
        plan, ledger, _ = self._session(client, job)
        prior = self.store.load_claims(client, job)
        claims = engine.deadline_claims(plan, ledger, policy, prior)
        document, digest = engine.snapshot(plan, ledger, claims)
        revision, created = self.store.put_delivery(client, job, document, digest)
        if created:
            stored = {
                position: {'revision': revision, **claim}
                for position, claim in claims.items()
                if position not in prior
            }
            self.store.save_claims(client, job, stored)
        for position, claim in claims.items():
            claim.setdefault('revision', revision)
        return {
            'client': client,
            'job': job,
            'revision': revision,
            'identity': digest,
            'created': created,
            'policy': policy,
            'output': document,
            'claims': [self._claim_view(position, claim)
                       for position, claim in sorted(claims.items())],
        }

    # ---- reads ----------------------------------------------------------

    def state(self, client, job):
        plan, ledger, _ = self._session(label(client, 'client'), label(job, 'job'))
        return self.state_view(plan, ledger)

    def state_view(self, plan, ledger):
        slots = engine.live_view(plan, ledger)
        counts = {}
        for slot in slots:
            counts[slot['status']] = counts.get(slot['status'], 0) + 1
        return {
            'client': plan.client,
            'job': plan.job,
            'fingerprint': plan.fingerprint,
            'slots': slots,
            'counts': dict(sorted(counts.items())),
            'ledger_size': len(ledger),
            'delivered_positions': sorted(
                row['position'] for row in self.store.load_claims(plan.client, plan.job).values()
            ),
        }

    def claim_report(self, client, job):
        account, key = label(client, 'client'), label(job, 'job')
        self._session(account, key)
        claims = self.store.load_claims(account, key)
        return {'client': account, 'job': key,
                'claims': [self._claim_view(position, claim)
                           for position, claim in sorted(claims.items())]}

    def canonical_identity(self, client, job):
        """Canonical scatter identity of the current ledger under the fixed dispatch."""

        account, key = label(client, 'client'), label(job, 'job')
        plan, ledger, _ = self._session(account, key)
        assembly = engine.canonical_assembly(plan, _plan_segment(plan), ledger)
        return {'client': account, 'job': key, 'identity': assembly.identity,
                'slots': assembly.document()['slots']}

    # ---- internals ------------------------------------------------------

    def _session(self, client, job):
        existing = self.store.load_session(client, job)
        if existing is None:
            raise KeyError(job)
        return existing

    @staticmethod
    def _claim_view(position, claim):
        return {
            'position': position,
            'revision': claim['revision'],
            'status': claim['status'],
            'value': claim['value'],
            'attribution': claim['attribution'],
            'delivered': True,
        }


def parse_packet_rows(raw, plan):
    """Validate external expert packets against the frozen plan's logical bounds."""

    if not isinstance(raw, list) or len(raw) > 200_000:
        raise ValueError('expected an array of expert responses')
    rows = []
    for record in raw:
        if not isinstance(record, dict):
            raise ValueError('response must be an object')
        position = index(record.get('position'), 'position', 0, plan.length - 1)
        expert = label(record.get('expert'), 'expert')
        value = coordinate(record.get('value'))
        rows.append({'position': position, 'expert': expert,
                     'value': value, 'origin': PACKET})
    return rows


def _plan_segment(plan):
    """Reconstruct the logical segment from the frozen plan for the canonical assembler."""

    from ..tokens.contracts import Segment, Token

    tokens = tuple(Token(position, (0.0,) * plan.width, tuple(plan.ranking_for(position)))
                   for position in plan.active)
    return Segment(plan.segment, plan.width, plan.length, tokens, len(tokens))
