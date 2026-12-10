from collections import Counter

from ..tokens.contracts import coordinate, index, label
from .contracts import Expert, Response
from .execute import forward, readiness, run


def read_all(raw, width):
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 64:
        raise ValueError('service requires 1 to 64 expert definitions')
    return {name: Expert.read(name, row, width) for name,row in raw.items()}


def calculate(segment, grants, raw):
    return run(segment, grants, read_all(raw, segment.width))


def receive(raw, segment):
    if not isinstance(raw, list) or len(raw) > 200_000:
        raise ValueError('expected an array of expert responses')
    indexed = {}
    for record in raw:
        if not isinstance(record, dict):
            raise ValueError('response must be an object')
        position = index(record.get('position'), 'position', 0, segment.length-1)
        name = label(record.get('expert'), 'expert')
        value = record.get('value')
        if isinstance(value, (int, float)) and type(value) is not bool and -1e22 <= value <= 1e22:
            response = Response(position, name, float(value))
        else:
            raise ValueError('invalid expert response value')
        if response.route in indexed and response != indexed[response.route]:
            raise ValueError('conflicting expert responses')
        indexed[response.route] = response
    return tuple(indexed[key] for key in sorted(indexed))


def report(grants, raw, width):
    catalog = read_all(raw, width)
    groups = Counter(grant.expert for grant in grants)
    return [{'name':name, 'available':available, 'grants':groups[name]}
            for name,available in sorted(readiness(grants,catalog).items())]


def check_returns(segment, grants, specification, supplied, tolerance=1e-9):
    tolerance = coordinate(tolerance)
    if tolerance < 0:
        raise ValueError('expert response tolerance must be nonnegative')
    expected, unavailable = calculate(segment,grants,specification)
    actual = receive(supplied,segment)
    a = {item.route:item.signal for item in expected}
    b = {item.route:item.signal for item in actual}
    deviations = []
    for route in sorted(a.keys() & b.keys()):
        if abs(a[route]-b[route]) > tolerance:
            deviations.append({'route':list(route),'actual':b[route],'expected':a[route]})
    return {
        'missing':[list(key) for key in sorted(a.keys()-b.keys())],
        'unsolicited':[list(key) for key in sorted(b.keys()-a.keys())],
        'unavailable':[list(item) for item in unavailable],
        'deviations':deviations,
        'equal':a.keys()==b.keys() and not deviations,
    }


def model_delta(before,after,width):
    a,b = read_all(before,width),read_all(after,width)
    rows = []
    for name in sorted(a.keys() & b.keys()):
        left,right = a[name],b[name]
        diff = [y-x for x,y in zip(left.coefficients,right.coefficients)]
        if any(diff) or left.bias!=right.bias or left.online!=right.online:
            rows.append({'expert':name,'online_changed':left.online!=right.online,
                         'coefficient_delta':diff,'bias_delta':right.bias-left.bias})
    return {'added':sorted(b.keys()-a.keys()),'removed':sorted(a.keys()-b.keys()),'changes':rows}


def signal_profile(responses):
    from math import fsum

    grouped = {}
    for item in responses:
        grouped.setdefault(item.name,[]).append(item.signal)
    detail = {}
    for name,values in sorted(grouped.items()):
        detail[name] = {
            'count':len(values), 'minimum':min(values), 'maximum':max(values),
            'mean':fsum(values)/len(values), 'zero':sum(value==0 for value in values),
        }
    return detail


def refit_report(segment, grants, before, after):
    first,missing_before = calculate(segment,grants,before)
    second,missing_after = calculate(segment,grants,after)
    return {'before':signal_profile(first),'after':signal_profile(second),
            'missing_before':[list(key) for key in missing_before],
            'missing_after':[list(key) for key in missing_after],
            'models':model_delta(before,after,segment.width)}


def calibrate(expert_name, specification, width, reference, axis, penalty=0.0):
    from ..tokens.contracts import vector
    from .coefficients import fit_report

    width = index(width,'width',1,128)
    original = Expert.read(expert_name,specification,width)
    axis = index(axis,'axis',0,width-1)
    penalty = coordinate(penalty)
    if penalty < 0 or not isinstance(reference,list) or not 2<=len(reference)<=20_000:
        raise ValueError('expected 2 to 20000 reference rows and a nonnegative penalty')
    samples = []
    for row in reference:
        if not isinstance(row,dict):
            raise ValueError('each response reference must be an object')
        samples.append((vector(row.get('input'),width),coordinate(row.get('output'))))
    replacement,rmse = fit_report(original,samples,axis,penalty)
    if any(abs(value)>1e9 for value in (*replacement.coefficients,replacement.bias)):
        raise ValueError('fitted parameters exceed supported expert bounds')
    return {'model':replacement.document(),'rmse':rmse,'axis':axis,'samples':len(samples),
            'delta':replacement.coefficients[axis]-original.coefficients[axis]}


def expert_work(segment, grants, sizes):
    if not isinstance(sizes,dict) or len(sizes)>64:
        raise ValueError('expert batch limits must be a bounded map')
    batches = {label(name,'expert'):index(value,'batch limit',1,4096) for name,value in sizes.items()}
    features = {item.position:item for item in segment.tokens}
    requested = {}
    for grant in grants:
        requested.setdefault(grant.expert,[]).append(grant)
    report = {}
    for name,assigned in sorted(requested.items()):
        if name not in batches:
            raise ValueError(f'expert {name} is missing a batch limit')
        width = batches[name]
        groups = []
        for begin in range(0,len(assigned),width):
            records = assigned[begin:begin+width]
            groups.append({
                'count':len(records),
                'unused':width-len(records),
                'positions':[record.position for record in records],
                'features':[list(features[record.position].values) for record in records],
                'weights':[record.weight for record in records],
            })
        report[name] = {'limit':width,'batches':groups,'rows':len(assigned)}
    return report
