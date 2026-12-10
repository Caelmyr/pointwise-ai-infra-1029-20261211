#!/usr/bin/env python3
"""End-to-end duty-desk scenario for Harbormoe.

Runs, against a fresh on-disk database, the full flow requested from the client
entry point:

  1. batched / single-pack / reversed / dirty-padding equivalence,
  2. an incident where the preferred expert is missing and a backup is adopted,
  3. preferred-expert recovery proving the adopted value cannot be taken away,
  4. a process restart, idempotent redelivery and late-result isolation,
  5. the alternative HOLD policy on a second database.

Run with isolated mode and fixture paths as arguments::

    python3 -I scripts/desk_flow.py /workspace/fixtures /tmp/harbormoe-e2e
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from harbormoe.console.routes import Console  # noqa: E402


def show(title, payload):
    print(f'-- {title}')
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def expect(console, method, route, body=None, status=200):
    code, result = console.act(method, route, {} if body is None else body)
    if code != status:
        raise AssertionError(f'{method} {route} -> {code}: {result}')
    return result


def equivalence_suite(fixtures, workdir):
    complete = json.loads((fixtures / 'complete.json').read_text(encoding='utf-8'))
    single = json.loads((fixtures / 'single-pack.json').read_text(encoding='utf-8'))
    identities = []

    # Batched microbatches, one expert packet at a time, then reversed order.
    for name, payload, packets in (
        ('batched, piecewise', complete, [[row] for row in _offers(complete)]),
        ('single physical pack', single, [_offers(single)]),
        ('reversed receipts', complete, [list(reversed(_offers(complete)))]),
    ):
        console = Console(workdir / f'equiv-{name.split()[0]}.db')
        expect(console, 'POST', '/desk/open', payload)
        for packet in packets:
            expect(console, 'POST', '/desk/packet',
                   {'client': 'quay', 'job': 'shift-call', 'responses': packet})
        identity = expect(console, 'GET', '/desk/identity?client=quay&job=shift-call')
        identities.append(identity['identity'])
        show(name, identity['slots'])

    # Dirty padding: garbage in masked slots plus a packet aimed at padded position 1.
    dirty = json.loads(json.dumps(complete))
    for batch in dirty['input']['batches']:
        for ordinal, bit in enumerate(batch['valid']):
            if bit == '0':
                batch['rows'][ordinal] = {
                    'position': 1, 'values': [float('inf')],
                    'gate': {'generic': 1e9, 'harbor-specialist': -1e9},
                }
    console = Console(workdir / 'equiv-dirty.db')
    expect(console, 'POST', '/desk/open', dirty)
    packet = expect(console, 'POST', '/desk/packet',
                    {'client': 'quay', 'job': 'shift-call',
                     'responses': _offers(complete) + [
                         {'position': 1, 'expert': 'generic', 'value': 999}]})
    assert packet['padding_rejected'] == [[1, 'generic']], packet
    identities.append(
        expect(console, 'GET', '/desk/identity?client=quay&job=shift-call')['identity'])

    if len(set(identities)) != 1:
        raise AssertionError(f'ingestion modes diverged: {identities}')
    print(f'equivalence: all four modes share scatter identity {identities[0][:12]}...\n')


def _offers(payload):
    return expect(Console(':memory:'), 'POST', '/preview', payload)['routing']['offered']


def incident_flow(fixtures, workdir):
    incident = json.loads((fixtures / 'incident.json').read_text(encoding='utf-8'))
    complete = json.loads((fixtures / 'complete.json').read_text(encoding='utf-8'))
    database = workdir / 'incident.db'
    console = Console(database)
    query = 'client=quay&job=shift-call'

    print('=== fallback policy: incident, deadline, recovery, restart ===')
    opened = expect(console, 'POST', '/desk/open', incident)
    show('incident opened (specialist offline)', opened['state'])
    backup = expect(console, 'POST', '/desk/packet',
                    {'client': 'quay', 'job': 'shift-call',
                     'responses': [{'position': 0, 'expert': 'generic', 'value': 4}]})
    show('backup prediction 4 received for position 0', backup['state']['counts'])

    first = expect(console, 'POST', '/desk/deadline',
                   {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
    show('first deadline delivery (revision 1)', first['output'])
    assert first['revision'] == 1 and first['created'] is True

    redeliver = expect(console, 'POST', '/desk/deadline',
                       {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
    assert (redeliver['revision'], redeliver['created']) == (1, False)
    print('identical deadline resend reuses revision 1 (no new delivery version)\n')

    # ---- restart before the preferred expert has recovered ----
    console = Console(database)
    print('--- process restarted, reopening the same database ---')
    again = expect(console, 'POST', '/desk/deadline',
                   {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
    assert (again['revision'], again['created']) == (1, False)
    print('resending the exact delivery after restart reads back revision 1, no new version')
    original = expect(console, 'GET', f'/reply?{query}&revision=1')
    assert original['output']['slots'][0]['value'] == 4.0
    print('the original revision 1 confirmation still reads back the adopted value 4')

    # A late, mathematically correct preferred reply touches an already delivered
    # position; the padding position in the same packet must never become a value.
    late = expect(console, 'POST', '/desk/packet',
                  {'client': 'quay', 'job': 'shift-call',
                   'responses': [
                       {'position': 0, 'expert': 'harbor-specialist', 'value': 20},
                       {'position': 1, 'expert': 'generic', 'value': 99},
                   ]})
    show('late mathematically-correct preferred reply + padding junk',
         {'accepted': late['accepted'], 'padding_rejected': late['padding_rejected']})
    assert late['accepted'] == 1 and late['padding_rejected'] == [[1, 'generic']]

    # preferred expert formally recovers: complete.json replayed into the same desk
    recovered = expect(console, 'POST', '/desk/open', complete)
    show('preferred expert recovers (complete.json replayed)',
         {'local_responses': recovered['local_responses'], 'duplicates': recovered['duplicates']})
    second = expect(console, 'POST', '/desk/deadline',
                    {'client': 'quay', 'job': 'shift-call', 'policy': 'fallback'})
    show('deadline after recovery: adopted 4 kept, late preferred 20 only an extra',
         second['output'])
    assert second['revision'] == 2 and second['created'] is True
    assert second['output']['slots'][0]['value'] == 4.0
    assert [0, 'harbor-specialist'] in second['output']['extras']

    reply = expect(console, 'GET', f'/reply?{query}')
    positions = expect(console, 'POST', '/positions',
                       {'client': 'quay', 'job': 'shift-call', 'positions': [2, 1, 0]})
    history = expect(console, 'GET', f'/history?{query}&limit=10')
    claims = expect(console, 'GET', f'/desk/claims?{query}')
    show('client /reply current revision', reply)
    show('position interface (order 2,1,0)', positions)
    show('historical confirmations', [
        {'revision': row['revision'], 'identity': row['identity'][:12]} for row in history])
    show('per-position claims with attribution', claims)
    assert reply['output']['slots'][0]['value'] == 4.0
    assert reply['output']['slots'][1]['status'] == 'pad'
    assert reply['output']['slots'][1]['value'] is None
    assert reply['output']['slots'][2]['value'] == 6.0


def hold_flow(fixtures, workdir):
    incident = json.loads((fixtures / 'incident.json').read_text(encoding='utf-8'))
    complete = json.loads((fixtures / 'complete.json').read_text(encoding='utf-8'))
    console = Console(workdir / 'hold.db')
    print('\n=== hold policy: position 0 stays open, then continues ===')
    expect(console, 'POST', '/desk/open', incident)
    first = expect(console, 'POST', '/desk/deadline',
                   {'client': 'quay', 'job': 'shift-call', 'policy': 'hold'})
    show('hold deadline: position 2 delivered on time, position 0 waits', first['output'])
    expect(console, 'POST', '/desk/open', complete)
    second = expect(console, 'POST', '/desk/deadline',
                    {'client': 'quay', 'job': 'shift-call', 'policy': 'hold'})
    show('continuation: preferred 20 fills the previously open position', second['output'])
    timeline = expect(console, 'GET',
                      '/reply/timeline?client=quay&job=shift-call&position=0')
    show('timeline distinguishes first delivery from actual continuation', timeline)
    assert [(row['revision'], row['state']['status']) for row in timeline] == [
        (1, 'waiting'), (2, 'ready')]


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    fixtures, workdir = Path(argv[1]), Path(argv[2])
    workdir.mkdir(parents=True, exist_ok=True)
    equivalence_suite(fixtures, workdir)
    incident_flow(fixtures, workdir)
    hold_flow(fixtures, workdir)
    print('\nall duty-desk scenario assertions passed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
