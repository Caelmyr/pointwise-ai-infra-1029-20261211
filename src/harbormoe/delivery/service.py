from collections import Counter

from ..scatter.service import compose
from ..tokens.contracts import index, label
from .cache import Replies
from .contracts import state_at


class Broker:
    def __init__(self,database):
        self.replies = Replies(database)

    def push(self,payload):
        client = label(payload.get('client'),'client')
        name = label(payload.get('job'),'job')
        result, _ = compose(payload)
        return self.replies.put(client,name,result).document()

    def retrieve(self,client,job,revision=None):
        account = label(client,'client')
        key = label(job,'job')
        version = None if revision is None else index(revision,'revision',1,2**53)
        return self.replies.get(account,key,version).document()

    def via_positions(self, payload):
        account = label(payload.get('client'),'client')
        job = label(payload.get('job'),'job')
        expected = payload.get('revision')
        if expected is not None:
            expected = index(expected,'revision',1,2**53)
        positions = payload.get('positions')
        if not isinstance(positions,list) or len(positions)>10_000:
            raise ValueError('expected a list of response positions')
        reply = self.replies.get(account,job,expected)
        selected = [state_at(reply,index(place,'position',0,100_000)) for place in positions]
        return {'client':account,'job':job,'revision':reply.revision,'selected':selected}

    def history(self,client,job,limit):
        return [reply.document() for reply in self.replies.past(label(client,'client'),label(job,'job'),index(limit,'limit',1,100))]

    def overview(self,client,job):
        reply = self.retrieve(client,job)
        selected = Counter(slot['status'] for slot in reply['output']['slots'])
        return {'client':client,'job':job,'revision':reply['revision'],'states':dict(sorted(selected.items()))}

    def jobs(self,client):
        return self.replies.jobs(label(client,'client'))

    def slice(self, client, job, start, stop, revision=None):
        raw = self.retrieve(client,job,revision)
        source = raw['output']['slots']
        first = index(start,'offset',0,len(source))
        last = index(stop,'limit',first,len(source))
        return {
            'client':raw['client'], 'job':raw['job'], 'revision':raw['revision'],
            'from':first, 'until':last, 'positions':source[first:last], 'total':len(source),
        }

    def differences(self,client,job,first,second):
        a,b = (self.retrieve(client,job,version) for version in (first,second))
        original = {slot['position']:slot for slot in a['output']['slots']}
        current = {slot['position']:slot for slot in b['output']['slots']}
        differences = []
        for offset in sorted(original.keys() | current.keys()):
            left,right = original.get(offset),current.get(offset)
            if left != right:
                differences.append({'position':offset,'before':left,'after':right})
        return {'client':client,'job':job,'first':a['revision'],'second':b['revision'],
                'same_identity':a['identity']==b['identity'],'positions':differences}

    def timeline(self,client,job,position,limit):
        records = self.history(client,job,limit)
        position = index(position,'position',0,99_999)
        changes = []
        prior = None
        for row in records[::-1]:
            slots = row['output']['slots']
            current = slots[position] if position < len(slots) else None
            if current != prior:
                changes.append({'revision':row['revision'],'position':position,'state':current})
            prior = current
        return changes

    def changed_jobs(self,client,known):
        if not isinstance(known,dict) or len(known)>10_000:
            raise ValueError('expected a bounded map of job revisions')
        checked = {label(key,'job'):index(revision,'revision',0,2**53) for key,revision in known.items()}
        current = self.jobs(client)
        mismatch = {job:{'last_seen':checked.get(job),'revision':version}
                    for job,version in current.items() if checked.get(job)!=version}
        return {'jobs':mismatch,'unknown':sorted(checked.keys()-current.keys())}

    def span_stability(self, client, job, start, end, limit=10):
        snapshots = self.history(client,job,limit)
        if not snapshots:
            raise KeyError(job)
        first = index(start, 'from', 0, 100_000)
        last = index(end, 'until', first+1, 100_000)
        expected = {}
        changes = []
        for resolution in snapshots[::-1]:
            for row in resolution['output']['slots'][first:last]:
                position = row['position']
                if position in expected and expected[position]['value']!=row['value']:
                    changes.append({'position':position,'revision':resolution['revision'],
                                    'old':expected[position]['value'],'new':row['value']})
                if row['status']=='ready':
                    expected[position] = row
        return {'complete':len(expected)==last-first,'changed':changes, 'observed':sorted(expected)}
