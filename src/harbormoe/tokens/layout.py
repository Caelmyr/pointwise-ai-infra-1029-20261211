from .contracts import Token, coordinate, index, label, vector


def decode(record, length, width):
    if not isinstance(record, dict):
        raise ValueError('each token must be an object')
    pos = index(record.get('position'), 'position', 0, length - 1)
    gate = record.get('gate')
    if not isinstance(gate, dict) or not 1 <= len(gate) <= 64:
        raise ValueError('gate entries must describe 1 to 64 expert scores')
    return Token(pos, vector(record.get('values'), width),
                 tuple(sorted((label(name, 'expert'), coordinate(score)) for name, score in gate.items())))


def decode_batch(batch, length, width):
    if not isinstance(batch, dict):
        raise ValueError('expected a microbatch object')
    rows, mask = batch.get('rows'), batch.get('valid')
    if not isinstance(rows, list) or len(rows) > 8192 or not isinstance(mask, str) or len(mask) != len(rows):
        raise ValueError('microbatch mask must match its physical slots')
    if set(mask) - {'0','1'}:
        raise ValueError('mask must contain only 0 and 1')
    return [decode(row, length, width) for row, bit in zip(rows, mask) if bit == '1'], len(rows)


def chunk(tokens, size, alignment):
    size = index(size, 'microbatch size', 1, 8192)
    alignment = index(alignment, 'padding alignment', 1, 8192)
    for start in range(0, len(tokens), size):
        values = [token.document() for token in tokens[start:start+size]]
        extra = (-len(values)) % alignment
        if len(values) + extra > 8192:
            raise ValueError('padded microbatch exceeds 8192 slots')
        yield {'rows':values+[None]*extra, 'valid':'1'*len(values)+'0'*extra}
