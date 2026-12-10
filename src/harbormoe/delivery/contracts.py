from dataclasses import dataclass


@dataclass(frozen=True)
class Reply:
    client: str
    job: str
    revision: int
    identity: str
    result: dict

    def document(self):
        return {'client':self.client,'job':self.job,'revision':self.revision,
                'identity':self.identity,'output':self.result}


def state_at(reply, position):
    if not 0 <= position < len(reply.result['slots']):
        raise ValueError('position outside stored response')
    selection = reply.result['slots'][position]
    if selection['position'] != position:
        raise ValueError('stored response index is inconsistent')
    return selection
