from collections import defaultdict
from math import fsum

from .contracts import Assembly, Slot


def assemble(segment, grants, returns):
    positions = {row.position for row in segment.tokens}
    assigned = defaultdict(list)
    for grant in grants:
        if grant.position not in positions:
            raise ValueError('route addresses a padded position')
        assigned[grant.position].append(grant)
    answers = {response.route:response.signal for response in returns}
    used = set()
    output = []
    for place in range(segment.length):
        if place not in positions:
            output.append(Slot(place, 'pad', None))
            continue
        waiting, contributors, values = [], [], []
        for route in assigned[place]:
            if route.address in answers:
                used.add(route.address)
                contributors.append(route.expert)
                values.append(route.weight*answers[route.address])
            else:
                waiting.append(route.expert)
        ready = not waiting and bool(assigned[place])
        output.append(Slot(place, 'ready' if ready else 'waiting', fsum(values) if ready else None,
                           tuple(contributors), tuple(waiting)))
    return Assembly(segment.key,tuple(output),tuple(sorted(answers.keys()-used)))
