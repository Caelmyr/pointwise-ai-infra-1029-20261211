from collections import defaultdict
from math import fsum

from ..experts.contracts import Response
from ..experts.execute import forward
from ..experts.service import read_all
from ..gates.contracts import Rule
from ..gates.rank import choose
from ..scatter.assemble import assemble
from ..tokens.service import prepare
from .contracts import (
    FALLBACK, FALLBACK_READY, LOCAL, PACKET, PAD, Plan, READY, WAITING,
    canonical_digest, fallback_attribution, preferred_attribution, slot_document,
)


def build_plan(client, job, payload):
    """Canonicalize the request and freeze its dispatch for the request's life."""

    segment = prepare(payload.get('input'))
    rule = Rule.read(payload.get('rule'))
    grants = tuple(item for token in segment.tokens for item in choose(token, rule))
    ranking = tuple(
        (token.position, tuple(sorted(token.gate, key=lambda row: (-row[1], row[0]))))
        for token in segment.tokens
    )
    fingerprint = canonical_digest({
        'segment': segment.key,
        'length': segment.length,
        'width': segment.width,
        'tokens': [token.document() for token in segment.tokens],
        'rule': {'top_k': rule.size, 'temperature': rule.temperature},
    })
    return Plan(
        client, job, segment.key, segment.length, segment.width,
        tuple(token.position for token in segment.tokens), grants, ranking, fingerprint,
    )


def local_responses(plan, payload):
    """Affine expert library results, tagged with the route they legitimately answer."""

    segment = prepare(payload.get('input'))
    inventory = read_all(payload.get('experts'), segment.width)
    features = {token.position: token for token in segment.tokens}
    produced = []
    for grant in plan.grants:
        model = inventory.get(grant.expert)
        if model is not None and model.online:
            answer = forward(model, features[grant.position])
            produced.append({
                'position': answer.position,
                'expert': answer.name,
                'value': answer.signal,
                'origin': LOCAL,
            })
    return produced


def merge_ledger(existing, rows, active):
    """Merge incoming response rows by (position, expert).

    Duplicate identical receipts change nothing. A different value at an address that
    already holds a valid response is a conflict and never replaces it. Padding
    addresses are not part of the dispatch and are rejected before the ledger.
    """

    ledger = dict(existing)
    duplicates, conflicts, rejected_padding = [], [], []
    active_positions = set(active)
    for row in rows:
        address = (int(row['position']), str(row['expert']))
        value = float(row['value'])
        origin = row.get('origin', PACKET)
        if address[0] not in active_positions:
            rejected_padding.append(list(address))
            continue
        incoming = {'value': value, 'origin': origin}
        current = ledger.get(address)
        if current is None:
            ledger[address] = incoming
        elif current['value'] == value:
            duplicates.append(list(address))
        else:
            conflicts.append({
                'address': list(address),
                'kept': current['value'],
                'rejected': value,
            })
    return ledger, duplicates, conflicts, rejected_padding


def grants_by_position(plan):
    grouped = defaultdict(list)
    for grant in plan.grants:
        grouped[grant.position].append(grant)
    return grouped


def live_slot(plan, position, ledger, grouped, active):
    if position not in active:
        return slot_document(position, PAD, None, (), (), None)
    waiting, contributors, terms = [], [], []
    for grant in grouped[position]:
        row = ledger.get(grant.address)
        if row is None:
            waiting.append(grant.expert)
        else:
            contributors.append(grant.expert)
            terms.append(grant.weight * row['value'])
    if waiting:
        return slot_document(position, WAITING, None, tuple(contributors), tuple(waiting), None)
    value = fsum(terms)
    return slot_document(position, READY, value, tuple(contributors), (), preferred_attribution())


def live_view(plan, ledger):
    grouped = grants_by_position(plan)
    active = set(plan.active)
    return [live_slot(plan, place, ledger, grouped, active) for place in range(plan.length)]


def preferred_missing(plan, ledger):
    grouped = grants_by_position(plan)
    missing = {}
    for position in plan.active:
        absent = [grant.expert for grant in grouped[position] if grant.address not in ledger]
        if absent:
            missing[position] = absent
    return missing


def fallback_choice(plan, position, missing, ledger):
    """Highest-gate-ranked expert at this position whose response is usable.

    The preferred set is tried first; if every preferred expert is absent the
    ranking continues into backup experts below the top-k boundary.
    """

    preferred = {grant.expert for grant in plan.grants if grant.position == position}
    ranked = list(plan.ranking_for(position))
    ordered = [name for name, _ in ranked if name in preferred] + \
        [name for name, _ in ranked if name not in preferred]
    for name in ordered:
        row = ledger.get((position, name))
        if row is not None:
            return name, row['value'], name not in preferred
    return None, None, False


def deadline_claims(plan, ledger, policy, prior_claims):
    """Decide, per still-unclaimed logical position, what this delivery may adopt."""

    grouped = grants_by_position(plan)
    missing = preferred_missing(plan, ledger)
    claims = dict(prior_claims)
    for position in plan.active:
        if position in claims:
            continue
        if position not in missing:
            terms = [grant.weight * ledger[grant.address]['value'] for grant in grouped[position]]
            claims[position] = {
                'position': position,
                'status': READY,
                'value': fsum(terms),
                'contributors': [grant.expert for grant in grouped[position]],
                'waiting': [],
                'attribution': preferred_attribution(),
            }
        elif policy == FALLBACK:
            expert, value, is_backup = fallback_choice(plan, position, missing[position], ledger)
            if expert is None:
                continue
            claims[position] = {
                'position': position,
                'status': FALLBACK_READY if is_backup else READY,
                'value': value,
                'contributors': [expert],
                'waiting': missing[position],
                'attribution': fallback_attribution(expert, missing[position]),
            }
        # HOLD: the position remains waiting and keeps its chance for the preferred reply.
    return claims


def snapshot(plan, ledger, claims):
    """The delivered document: claimed positions are frozen, others show live state."""

    grouped = grants_by_position(plan)
    active = set(plan.active)
    slots, used = [], set()
    for place in range(plan.length):
        if place not in active:
            slots.append(slot_document(place, PAD, None, (), (), None))
        elif place in claims:
            claim = claims[place]
            slots.append(slot_document(
                claim['position'], claim['status'], claim['value'],
                claim['contributors'], claim['waiting'], claim['attribution'],
            ))
            for expert in claim['contributors']:
                if (place, expert) in ledger:
                    used.add((place, expert))
        else:
            slots.append(live_slot(plan, place, ledger, grouped, active))
    extras = tuple(sorted(address for address in ledger if address not in used))
    document = {
        'segment': plan.segment,
        'slots': slots,
        'extras': [list(address) for address in extras],
    }
    return document, canonical_digest(document)


def canonical_assembly(plan, segment, ledger):
    """Scatter identity under the canonical assembler for a fixed dispatch.

    Only ledger rows matching this request's grants participate, so packet order,
    batching, duplicates and unsolicited padding never move a logical position.
    """

    granted = {grant.address for grant in plan.grants}
    returns = tuple(
        Response(position, expert, row['value'])
        for (position, expert), row in sorted(ledger.items())
        if (position, expert) in granted
    )
    return assemble(segment, plan.grants, returns)
