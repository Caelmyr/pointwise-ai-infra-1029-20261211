from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class Slot:
    position: int
    status: str
    value: float | None
    contributors: tuple[str, ...] = ()
    waiting: tuple[str, ...] = ()

    def document(self):
        return {'position':self.position, 'status':self.status, 'value':self.value,
                'contributors':list(self.contributors),'waiting':list(self.waiting)}


@dataclass(frozen=True)
class Assembly:
    segment: str
    slots: tuple[Slot, ...]
    extras: tuple[tuple, ...]

    def document(self):
        return {'segment':self.segment,'slots':[slot.document() for slot in self.slots],
                'extras':[list(address) for address in self.extras]}

    @property
    def identity(self):
        wire = json.dumps(self.document(), sort_keys=True, allow_nan=False, separators=(',',':'))
        return sha256(wire.encode('ascii')).hexdigest()
