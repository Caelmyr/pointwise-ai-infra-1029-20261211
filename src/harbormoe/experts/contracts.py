from dataclasses import dataclass

from ..tokens.contracts import coordinate, label, vector


@dataclass(frozen=True)
class Expert:
    name: str
    coefficients: tuple[float, ...]
    bias: float
    online: bool

    @classmethod
    def read(cls, name, record, width):
        name = label(name, 'expert')
        if not isinstance(record, dict) or type(record.get('online', True)) is not bool:
            raise ValueError('expected a bounded expert definition')
        return cls(name, vector(record.get('row'), width), coordinate(record.get('bias',0)), record.get('online',True))

    def document(self):
        return {'name':self.name, 'row':list(self.coefficients), 'bias':self.bias, 'online':self.online}


@dataclass(frozen=True)
class Response:
    position: int
    name: str
    signal: float

    @property
    def route(self):
        return self.position, self.name

    def document(self):
        return {'position':self.position, 'expert':self.name, 'value':self.signal}
