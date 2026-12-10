from dataclasses import dataclass

from ..tokens.contracts import coordinate, index


@dataclass(frozen=True)
class Rule:
    size: int
    temperature: float

    @classmethod
    def read(cls, settings):
        if settings is None:
            settings = {}
        if not isinstance(settings, dict):
            raise ValueError('expected routing rule settings')
        temperature = coordinate(settings.get('temperature', 1.0))
        if temperature < 1e-7:
            raise ValueError('temperature is below gate precision')
        return cls(index(settings.get('top_k', 1), 'top_k', 1, 16), temperature)


@dataclass(frozen=True)
class Grant:
    position: int
    expert: str
    weight: float
    logit: float

    @property
    def address(self):
        return self.position, self.expert

    def document(self):
        return {'position':self.position, 'expert':self.expert, 'weight':self.weight, 'logit':self.logit}
