from math import fsum

from .contracts import Response


def forward(expert, token):
    if len(expert.coefficients) != len(token.values):
        raise ValueError('model and token widths differ')
    value = fsum(coefficient*coordinate for coefficient,coordinate in zip(expert.coefficients, token.values)) + expert.bias
    return Response(token.position, expert.name, value)


def run(segment, grants, inventory):
    values = {row.position:row for row in segment.tokens}
    returns, lacking = [], []
    for grant in grants:
        model = inventory.get(grant.expert)
        if model is None or not model.online:
            lacking.append(grant.address)
        else:
            returns.append(forward(model, values[grant.position]))
    return tuple(returns), tuple(lacking)


def readiness(grants, inventory):
    checked = {name:model.online for name, model in inventory.items()}
    return {item.expert:checked.get(item.expert,False) for item in grants}
