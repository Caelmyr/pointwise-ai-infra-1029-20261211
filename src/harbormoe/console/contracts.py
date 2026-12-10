import json
from urllib.parse import parse_qsl, urlsplit


def read_endpoint(target):
    parsed = urlsplit(target)
    pairs = parse_qsl(parsed.query,max_num_fields=20,keep_blank_values=True)
    query = dict(pairs)
    if len(query)!=len(pairs):
        raise ValueError('query parameters must be unique')
    return parsed.path,query


def numeric(query,key,default=None):
    if key not in query:
        return default
    value = query[key]
    if not value.isascii() or not value.isdecimal() or len(value)>16:
        raise ValueError(f'{key} must be an integer query value')
    return int(value)


def parse_content(stream,size):
    amount = int(size or 0)
    if not 0<amount<=32_000_000:
        raise ValueError('payload is empty or oversized')
    body = stream.read(amount)
    if len(body)!=amount:
        raise ValueError('request terminated early')
    return json.loads(body)


def encode(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')


def headers(status,summary,body):
    records = {
        'Content-Type':'application/json; charset=utf-8',
        'Content-Length':str(len(body)),
        'Cache-Control':'no-store',
    }
    if status==405:
        records['Allow'] = ', '.join(summary['allowed'])
    if status==503:
        records['Retry-After'] = '1'
    return records


def batch_budget(payload, maximum):
    if maximum < 0:
        raise ValueError('budget must be nonnegative')
    actual = len(encode(payload))
    return {'bytes':actual,'limit':maximum,'accepted':actual<=maximum,'spare':maximum-actual}
