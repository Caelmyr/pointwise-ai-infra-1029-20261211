from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Token:
    position: int
    values: tuple[float, ...]
    gate: tuple[tuple[str, float], ...]

    def document(self):
        return {'position':self.position, 'values':list(self.values), 'gate':dict(self.gate)}


@dataclass(frozen=True)
class Segment:
    key: str
    width: int
    length: int
    tokens: tuple[Token, ...]
    physical: int

    def document(self):
        return {'segment':self.key, 'width':self.width, 'length':self.length,
                'active':[item.position for item in self.tokens], 'slots':self.physical}


def label(value, field):
    if not isinstance(value, str) or not 1 <= len(value) <= 80:
        raise ValueError(f'{field} requires a stable display key')
    if not all(x.isascii() and (x.isalnum() or x in '-_.') for x in value):
        raise ValueError(f'{field} contains unsafe characters')
    return value


def index(value, field, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f'{field} must be an integer in [{lower},{upper}]')
    return value


def coordinate(value):
    if type(value) not in (float, int) or not -1e9 <= value <= 1e9 or not isfinite(value):
        raise ValueError('coordinate must be finite and within model bounds')
    return float(value)


def vector(values, width):
    if not isinstance(values, list) or len(values) != width:
        raise ValueError('feature vector width changed')
    return tuple(map(coordinate, values))
