from collections import Counter
from math import fsum

from ..experts.service import calculate, receive, report
from ..gates.service import distribution, ranks, route
from ..tokens.service import prepare
from .assemble import assemble


def compose(payload):
    if not isinstance(payload, dict):
        raise ValueError('expected a route request')
    segment = prepare(payload.get('input'))
    grants = route(segment, payload.get('rule'))
    if 'responses' in payload:
        answers = receive(payload['responses'], segment)
        missing = None
    else:
        answers, missing = calculate(segment, grants, payload.get('experts'))
    assembly = assemble(segment, grants, answers)
    routing = {
        'distribution': distribution(grants),
        'desired': [item.document() for item in grants],
        'offered': [item.document() for item in answers],
        'unavailable': [list(address) for address in missing] if missing is not None else None,
        'inventory': None if 'experts' not in payload else report(grants,payload['experts'],segment.width),
    }
    return assembly, routing


def preview(payload):
    value, routes = compose(payload)
    return {'output':value.document(), 'identity':value.identity,'routing':routes,'summary':summarize(value)}


def summarize(assembly):
    flags = Counter(slot.status for slot in assembly.slots)
    available = [slot.value for slot in assembly.slots if slot.status=='ready']
    return {'counts':dict(sorted(flags.items())), 'extra_responses':len(assembly.extras),
            'mean_ready':fsum(available)/len(available) if available else None}


def comparison(first, second):
    if first.segment != second.segment or len(first.slots) != len(second.slots):
        raise ValueError('scatter comparison requires the same output shape')
    differences = []
    for a,b in zip(first.slots,second.slots):
        if a != b:
            differences.append({'position':a.position,'previous':a.document(),'current':b.document()})
    return {'identical':first==second,'differences':differences,'previous':summarize(first),'current':summarize(second)}


def gate_report(payload):
    return ranks(prepare(payload.get('input')),payload.get('rule'))


def weighted_terms(payload):
    row, routing = compose(payload)
    responses = {(item['position'],item['expert']):item['value'] for item in routing['offered']}
    groups = {slot.position:[] for slot in row.slots}
    for grant in routing['desired']:
        place,expert = grant['position'],grant['expert']
        value = responses.get((place,expert))
        groups[place].append({
            'expert':expert, 'weight':grant['weight'], 'signal':value,
            'applied':None if value is None else value*grant['weight'],
        })
    return {'segment':row.segment,'terms':[
        {'position':slot.position,'status':slot.status,'sum':slot.value,'terms':groups[slot.position]}
        for slot in row.slots
    ]}


def missing_spans(payload):
    value,_ = compose(payload)
    sections = []
    status = None
    for slot in value.slots:
        if status==slot.status:
            sections[-1]['until'] = slot.position+1
        else:
            status = slot.status
            sections.append({'from':slot.position,'until':slot.position+1,'status':status})
    return sections


def energy_budget(payload):
    assembly,routing = compose(payload)
    samples = [slot.value for slot in assembly.slots if slot.status=='ready']
    if not samples:
        return {'signal_power':None,'abs_peak':None,'eligible':0,'reply_count':len(routing['offered'])}
    return {'signal_power':fsum(value*value for value in samples)/len(samples),
            'abs_peak':max(map(abs,samples)), 'eligible':len(samples),'reply_count':len(routing['offered'])}


def compare_aligned_group(first_payload, second_payload, positions):
    from ..tokens.contracts import index

    first,_ = compose(first_payload)
    second,_ = compose(second_payload)
    if first.segment!=second.segment or len(first.slots)!=len(second.slots):
        raise ValueError('shape changed between aligned groups')
    if not isinstance(positions,list) or len(positions)>100_000:
        raise ValueError('positions must be a bounded list of output addresses')
    spans = [index(place,'position',0,len(first.slots)-1) for place in positions]
    available = []
    cover = []
    for place in spans:
        before,after = first.slots[place],second.slots[place]
        if before.status=='ready' and after.status=='ready':
            available.append(after.value-before.value)
        if before.status!=after.status:
            cover.append({'position':place,'before':before.status,'after':after.status})
    return {
        'selected':len(spans), 'both_ready':len(available),'coverage_changes':cover,
        'maximum_absolute_error':max(map(abs,available),default=None),
        'mean_delta':fsum(available)/len(available) if available else None,
    }
