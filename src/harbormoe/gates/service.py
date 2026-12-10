from collections import Counter, defaultdict
from math import fsum

from .contracts import Rule
from .rank import choose, scores_with_margin


def route(segment, settings=None):
    rule = Rule.read(settings)
    return tuple(item for token in segment.tokens for item in choose(token, rule))


def distribution(grants):
    dispatches = Counter()
    masses = defaultdict(list)
    for grant in grants:
        dispatches[grant.expert] += 1
        masses[grant.expert].append(grant.weight)
    return [{'expert':name, 'assignments':dispatches[name], 'total_weight':fsum(masses[name])}
            for name in sorted(dispatches)]


def ranks(segment, settings=None):
    rule = Rule.read(settings)
    return [scores_with_margin(token, rule) for token in segment.tokens]


def compare(first, second):
    current = {item.address:item for item in first}
    proposed = {item.address:item for item in second}
    shared = current.keys() & proposed.keys()
    return {
        'added':[list(key) for key in sorted(proposed.keys()-current.keys())],
        'removed':[list(key) for key in sorted(current.keys()-proposed.keys())],
        'weight_changes': [{'address':list(key),'delta':proposed[key].weight-current[key].weight}
                           for key in sorted(shared) if proposed[key].weight != current[key].weight],
    }


def episode(grants, load):
    reported = distribution(grants)
    result = []
    for row in reported:
        available = load.get(row['expert'])
        result.append({**row, 'available':available is True, 'requested_mass':row['total_weight'],
                       'ready_mass':row['total_weight'] if available is True else 0.0})
    return result


def load_breakdown(segment, settings, capacities):
    from ..tokens.contracts import index, label

    if not isinstance(capacities, dict) or len(capacities) > 64:
        raise ValueError('expected capacities for up to 64 experts')
    limits = {label(name, 'expert'): index(value, 'capacity', 0, 100_000) for name, value in capacities.items()}
    grants = route(segment, settings)
    sizes = defaultdict(list)
    for item in grants:
        sizes[item.expert].append(item)
    entries = []
    for expert in sorted(sizes.keys() | limits.keys()):
        slots = sizes[expert]
        capacity = limits.get(expert, 0)
        ordered = sorted(slots, key=lambda item: (-item.weight, item.position))
        admit, excess = ordered[:capacity], ordered[capacity:]
        entries.append({
            'expert': expert,
            'capacity': capacity,
            'admitted': [item.position for item in admit],
            'over_capacity': [item.position for item in excess],
            'lost_weight': fsum(item.weight for item in excess),
        })
    return entries


def temperature_sweep(segment, options):
    if not isinstance(options, list) or not 1 <= len(options) <= 16:
        raise ValueError('supply 1 to 16 routing rules')
    trials = []
    for option in options:
        spec = Rule.read(option)
        grants = route(segment, option)
        trials.append({
            'top_k': spec.size,
            'temperature': spec.temperature,
            'distribution': distribution(grants),
            'strongest': _largest_weight(grants),
        })
    return trials


def _largest_weight(grants):
    by_position = defaultdict(float)
    for item in grants:
        by_position[item.position] = max(by_position[item.position],item.weight)
    if not by_position:
        return None
    return fsum(by_position.values())/len(by_position)


def unselected_mass(segment, settings):
    from .rank import full_mass

    rule = Rule.read(settings)
    observations = []
    for token in segment.tokens:
        mass = full_mass(token, rule)
        observations.append({'position':token.position,'excluded_weight':mass})
    return observations


def route_overlap(segment,first,second):
    a = route(segment,first)
    b = route(segment,second)
    result = compare(a,b)
    combined = set(item.address for item in a) | set(item.address for item in b)
    shared = len(combined)-len(result['added'])-len(result['removed'])
    result['shared_fraction'] = shared/len(combined) if combined else None
    return result
