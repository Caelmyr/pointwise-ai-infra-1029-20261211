from random import Random

from ..gates.service import compare, route
from ..scatter.service import comparison, compose, preview
from ..tokens.contracts import index
from ..tokens.service import packed, prepare, profile
from .contracts import field_request, synthetic
from .timing import observe


def sample(broker):
    request = field_request()
    content = preview(request)
    written = broker.push(request)
    loaded = broker.retrieve(request['client'],request['job'])
    return {'preview':content,'written':written,'client_read':loaded}


def benchmark(size,seed,passes):
    size = index(size,'size',1,80_000)
    segment, experts = synthetic(size,seed)
    payload = {'input':packed(segment,37,8),'rule':{'top_k':3},'experts':experts}
    def project():
        value,_ = compose(payload)
        return {'identity':value.identity,'available':sum(slot.status=='ready' for slot in value.slots)}
    return observe(project,passes,size)


def replay(size,seed,passes):
    size = index(size,'size',1,5000)
    passes = index(passes,'passes',1,150)
    segment, expert = synthetic(size,seed)
    local = Random(seed^0xAB211)
    baseline = preview({'input':packed(segment,64),'rule':{'top_k':3},'experts':expert})
    errors = []
    for attempt in range(passes):
        data = packed(segment,local.randint(1,min(64,size)),4)
        local.shuffle(data['batches'])
        for group in data['batches']:
            for offset, valid in enumerate(group['valid']):
                if valid=='0':
                    group['rows'][offset] = {'position':0,'values':['junk']}
        external = baseline['routing']['offered'][:]
        local.shuffle(external)
        candidate = preview({'input':data,'rule':{'top_k':3},'responses':external})
        if candidate['identity']!=baseline['identity']:
            errors.append({'attempt':attempt,'actual':candidate['identity']})
    return {'equal':not errors,'positions':size,'errors':errors,'passes':passes,'expected':baseline['identity']}


def before_after(body):
    first,second = (body.get(name) for name in ('before','after'))
    a,_ = compose(first)
    b,_ = compose(second)
    orig,revised = (route(prepare(item.get('input')),item.get('rule')) for item in (first,second))
    return {'gates':compare(orig,revised),'output':comparison(a,b),
            'initial_shape':profile(prepare(first.get('input'))),'current_shape':profile(prepare(second.get('input')))}


def recheck(payload):
    from ..experts.service import check_returns

    segment = prepare(payload.get('input'))
    grants = route(segment, payload.get('rule'))
    return check_returns(segment,grants,payload.get('experts'),payload.get('responses'),payload.get('tolerance',1e-9))


def compare_inventory(payload):
    from ..experts.service import refit_report

    segment = prepare(payload.get('input'))
    return refit_report(segment,route(segment,payload.get('rule')),payload.get('before'),payload.get('after'))


def layout_compare(payload):
    from ..tokens.service import changes

    old = prepare(payload.get('before'))
    new = prepare(payload.get('after'))
    return {'before':profile(old),'after':profile(new),'changes':changes(old,new)}


def sweep(size,seed,passes):
    from math import log2

    size = index(size,'size',1,40_000)
    first = benchmark(size,seed,passes)
    second = benchmark(size*2,seed,passes)
    speed = second['p95_ms']/max(first['p95_ms'],1e-8)
    return {'short':first,'long':second,'latency_exponent':log2(speed),
            'peak_ratio':second['peak_bytes']/max(1,first['peak_bytes'])}


def distribution_sweep(payload):
    from ..gates.service import temperature_sweep

    segment = prepare(payload.get('input'))
    return {'segment':segment.key,'trials':temperature_sweep(segment,payload.get('rules'))}


def load_projection(payload):
    from ..gates.service import load_breakdown, unselected_mass

    segment = prepare(payload.get('input'))
    return {'allocation':load_breakdown(segment,payload.get('rule'),payload.get('capacities')),
            'gate_tail':unselected_mass(segment,payload.get('rule'))}


def padding_stats(payload):
    from ..tokens.service import active_ranges, padding_ranges

    segment = prepare(payload)
    active = active_ranges(segment)
    gaps = padding_ranges(segment)
    return {'covered':active,'pad':gaps,
            'fill_ratio':len(segment.tokens)/segment.length,'wire_slots':segment.physical,
            'wire_utilization':len(segment.tokens)/segment.physical if segment.physical else None}


def offline_effects(payload):
    from copy import deepcopy

    initial = deepcopy(payload)
    offline = initial.pop('affected',None)
    if not isinstance(offline,list) or not all(isinstance(name,str) for name in offline):
        raise ValueError('provide a list of expert names to inspect')
    outcomes = []
    for name in offline:
        if name not in initial.get('experts',{}):
            raise ValueError(f'unknown affected expert {name}')
        reduced = deepcopy(initial)
        reduced['experts'][name]['online'] = False
        diagnostic = before_after({'before':initial,'after':reduced})
        outcomes.append({'expert':name, 'coverage':diagnostic['output']['differences'],
                         'summary':diagnostic['output']['current']})
    return outcomes


def batch_dispatch(payload):
    from ..experts.service import expert_work

    segment = prepare(payload.get('input'))
    dispatch = expert_work(segment,route(segment,payload.get('rule')),payload.get('limits'))
    physical = 0
    expected = 0
    for groups in dispatch.values():
        for batch in groups['batches']:
            physical += batch['count']+batch['unused']
            expected += batch['count']
    return {'experts':dispatch,'slots':physical,'fill':expected/physical if physical else None}
