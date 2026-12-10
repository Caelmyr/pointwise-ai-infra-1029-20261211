from dataclasses import dataclass
from hashlib import sha256
import json

from ..gates.contracts import Grant

# Duty desk policies selected when a request reaches its reply deadline.
FALLBACK = 'fallback'
HOLD = 'hold'
POLICIES = (FALLBACK, HOLD)

# Logical position states. Pad is a structural blank, never a client value.
WAITING = 'waiting'
READY = 'ready'
PAD = 'pad'
FALLBACK_READY = 'fallback'

LOCAL = 'local'
PACKET = 'packet'


@dataclass(frozen=True)
class Plan:
    """The fixed routing contract for one (client, job) request."""

    client: str
    job: str
    segment: str
    length: int
    width: int
    active: tuple[int, ...]
    grants: tuple[Grant, ...]
    ranking: tuple[tuple[int, tuple[tuple[str, float], ...]], ...]
    fingerprint: str

    def ranking_for(self, position):
        for place, ordered in self.ranking:
            if place == position:
                return ordered
        return ()

    def document(self):
        return {
            'client': self.client,
            'job': self.job,
            'segment': self.segment,
            'length': self.length,
            'width': self.width,
            'active': list(self.active),
            'grants': [item.document() for item in self.grants],
            'ranking': [
                {'position': position, 'experts': [list(row) for row in ordered]}
                for position, ordered in self.ranking
            ],
            'fingerprint': self.fingerprint,
        }

    @classmethod
    def restore(cls, record):
        grants = tuple(
            Grant(item['position'], item['expert'], item['weight'], item['logit'])
            for item in record['grants']
        )
        ranking = tuple(
            (row['position'], tuple((name, logit) for name, logit in row['experts']))
            for row in record['ranking']
        )
        return cls(
            record['client'], record['job'], record['segment'], record['length'],
            record['width'], tuple(record['active']), grants, ranking, record['fingerprint'],
        )


def canonical_digest(document):
    wire = json.dumps(document, sort_keys=True, allow_nan=False, separators=(',', ':'))
    return sha256(wire.encode('ascii')).hexdigest()


def slot_document(position, status, value, contributors, waiting, attribution):
    return {
        'position': position,
        'status': status,
        'value': value,
        'contributors': list(contributors),
        'waiting': list(waiting),
        'attribution': attribution,
    }


def preferred_attribution():
    return {'source': 'preferred'}


def fallback_attribution(expert, missing):
    return {'source': FALLBACK, 'expert': expert, 'preferred_missing': list(missing)}
