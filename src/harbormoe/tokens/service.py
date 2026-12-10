from collections import Counter

from .contracts import Segment, index, label
from .layout import chunk, decode_batch


def prepare(request):
    if not isinstance(request, dict):
        raise ValueError('expected a segment object')
    key = label(request.get('segment'), 'segment')
    length = index(request.get('length'), 'length', 1, 100_000)
    width = index(request.get('width'), 'width', 1, 128)
    batches = request.get('batches')
    if not isinstance(batches, list) or len(batches) > 100_000:
        raise ValueError('batches must be a list of physical groups')
    selected = {}
    slots = 0
    for batch in batches:
        valid, count = decode_batch(batch, length, width)
        slots += count
        if slots > 500_000:
            raise ValueError('segment exceeds physical slot limit')
        for token in valid:
            prior = selected.get(token.position)
            if prior is not None and prior != token:
                raise ValueError(f'conflicting token at absolute position {token.position}')
            selected[token.position] = token
    return Segment(key, width, length, tuple(selected[p] for p in sorted(selected)), slots)


def packed(segment, limit=32, pad=1):
    return {'segment':segment.key, 'width':segment.width, 'length':segment.length,
            'batches':list(chunk(segment.tokens, limit, pad))}


def active_ranges(segment):
    groups = []
    start = previous = None
    for row in segment.tokens:
        if previous is None or row.position != previous + 1:
            if start is not None:
                groups.append([start, previous+1])
            start = row.position
        previous = row.position
    if start is not None:
        groups.append([start, previous+1])
    return groups


def profile(segment):
    offered = Counter(name for row in segment.tokens for name, _ in row.gate)
    return {'shape':segment.document(), 'ranges':active_ranges(segment),
            'candidates':dict(sorted(offered.items())), 'padded_positions':segment.length-len(segment.tokens)}


def window(segment, first, until):
    low = index(first, 'from', 0, segment.length - 1)
    high = index(until, 'until', low + 1, segment.length)
    return {
        'segment': segment.key,
        'from': low,
        'until': high,
        'tokens': [item.document() for item in segment.tokens if low <= item.position < high],
    }


def changes(before, after):
    if (before.key, before.length, before.width) != (after.key, after.length, after.width):
        raise ValueError('input shapes or identities differ')
    a = {row.position: row for row in before.tokens}
    b = {row.position: row for row in after.tokens}
    comparable = sorted(a.keys() & b.keys())
    return {
        'removed': sorted(a.keys() - b.keys()),
        'added': sorted(b.keys() - a.keys()),
        'vector_changed': [pos for pos in comparable if a[pos].values != b[pos].values],
        'gate_changed': [pos for pos in comparable if a[pos].gate != b[pos].gate],
    }


def padding_ranges(segment):
    ranges = []
    current = 0
    for first, last in active_ranges(segment):
        if current < first:
            ranges.append([current, first])
        current = last
    if current < segment.length:
        ranges.append([current, segment.length])
    return ranges


def remap(segment, groups):
    if not isinstance(groups,list) or len(groups)>100_000:
        raise ValueError('expected a list of token positions')
    source = {row.position:row for row in segment.tokens}
    result = []
    for value in groups:
        position = index(value,'position',0,segment.length-1)
        item = source.get(position)
        result.append({'position':position,'active':item is not None,'token':item.document() if item else None})
    return {'segment':segment.key,'retrieved':result}
