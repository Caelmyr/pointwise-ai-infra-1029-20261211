from heapq import nsmallest
from math import exp, fsum

from .contracts import Grant


def choose(token, rule):
    highest = nsmallest(rule.size, token.gate, key=lambda row: (-row[1], row[0]))
    peak = highest[0][1]
    masses = [exp((score-peak)/rule.temperature) for _, score in highest]
    divisor = fsum(masses)
    return tuple(Grant(token.position, name, mass/divisor, score) for (name, score), mass in zip(highest, masses))


def scores_with_margin(token, rule):
    ordered = sorted(token.gate, key=lambda row: (-row[1], row[0]))
    selected = ordered[:rule.size]
    rejected = ordered[rule.size:]
    border = selected[-1][1] - rejected[0][1] if rejected else None
    return {'position':token.position, 'selected':[name for name,_ in selected],
            'remaining':[name for name,_ in rejected], 'border_gap':border}


def full_mass(token, rule):
    ordered = sorted(token.gate,key=lambda row:(-row[1],row[0]))
    origin = ordered[0][1]
    weights = [exp((value-origin)/rule.temperature) for _,value in ordered]
    return fsum(weights[rule.size:])/fsum(weights)
