from contextlib import closing
import sqlite3

from ..delivery.service import Broker
from ..desk.service import Desk
from ..experts.service import calibrate
from ..gates.service import route_overlap
from ..diagnostics.service import batch_dispatch, before_after, compare_inventory, distribution_sweep, layout_compare, load_projection, offline_effects, padding_stats, recheck, sample
from ..scatter.service import compare_aligned_group, energy_budget, gate_report, missing_spans, preview, weighted_terms
from ..tokens.contracts import index
from ..tokens.service import padding_ranges, prepare, profile, remap, window
from .contracts import batch_budget, numeric, read_endpoint


class Console:
    def __init__(self,path):
        self.path = path

    def act(self,method,target,body):
        try:
            path,query = read_endpoint(target)
            if not isinstance(body,dict):
                raise ValueError('expected a request object')
            with closing(sqlite3.connect(self.path,timeout=3)) as connection:
                connection.execute('PRAGMA journal_mode=WAL')
                broker = Broker(connection)
                return dispatch(broker, Desk(connection), method,path,query,body)
        except KeyError as exc:
            return 404,{'status':'missing','key':str(exc.args[0])}
        except ValueError as exc:
            return 400,{'status':'invalid','detail':str(exc)}
        except sqlite3.OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            return 503,{'status':'journal-busy'}

    def demo(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return sample(Broker(connection))


def dispatch(broker,desk,method,path,query,body):
    client,job = query.get('client'),query.get('job')
    operations = {
        ('GET','/healthz'):lambda:{'status':'up'},
        ('GET','/routes'):lambda:[f'{verb} {endpoint}' for verb,endpoint in sorted(operations)],
        ('GET','/reply'):lambda:broker.retrieve(client,job,numeric(query,'revision')),
        ('GET','/history'):lambda:broker.history(client,job,numeric(query,'limit',20)),
        ('GET','/overview'):lambda:broker.overview(client,job),
        ('GET','/jobs'):lambda:broker.jobs(client),
        ('POST','/input'):lambda:profile(prepare(body)),
        ('POST','/gates'):lambda:gate_report(body),
        ('POST','/preview'):lambda:preview(body),
        ('POST','/compare'):lambda:before_after(body),
        ('POST','/publish'):lambda:broker.push(body),
        ('POST','/budget'):lambda:batch_budget(body,numeric(query,'limit',32_000_000)),
        ('POST','/padding'):lambda:padding_ranges(prepare(body)),
        ('POST','/input-window'):lambda:window(prepare(body),numeric(query,'from',0),numeric(query,'until')),
        ('POST','/input-diff'):lambda:layout_compare(body),
        ('POST','/terms'):lambda:weighted_terms(body),
        ('POST','/power'):lambda:energy_budget(body),
        ('POST','/spans'):lambda:missing_spans(body),
        ('POST','/ratios'):lambda:distribution_sweep(body),
        ('POST','/load'):lambda:load_projection(body),
        ('POST','/verify'):lambda:recheck(body),
        ('POST','/inventory-diff'):lambda:compare_inventory(body),
        ('POST','/jobs/check'):lambda:broker.changed_jobs(body.get('client'),body.get('known')),
        ('GET','/reply/diff'):lambda:broker.differences(client,job,numeric(query,'first'),numeric(query,'second')),
        ('GET','/reply/slice'):lambda:broker.slice(client,job,numeric(query,'from',0),numeric(query,'until'),numeric(query,'revision')),
        ('GET','/reply/timeline'):lambda:broker.timeline(client,job,numeric(query,'position',0),numeric(query,'limit',20)),
        ('POST','/router-compare'):lambda:route_overlap(prepare(body.get('input')),body.get('first'),body.get('second')),
        ('POST','/phase-compare'):lambda:compare_aligned_group(body.get('first'),body.get('second'),body.get('positions')),
        ('POST','/padding-stats'):lambda:padding_stats(body),
        ('POST','/offline-effects'):lambda:offline_effects(body),
        ('POST','/expert/calibrate'):lambda:calibrate(
            body.get('name'),body.get('expert'),index(body.get('width'),'width',1,128),
            body.get('reference'),body.get('axis',0),body.get('penalty',0.0),
        ),
        ('GET','/reply/stability'):lambda:broker.span_stability(
            client,job,numeric(query,'from',0),numeric(query,'until'),numeric(query,'limit',20),
        ),
        ('POST','/dispatch-groups'):lambda:batch_dispatch(body),
        ('POST','/tokens/lookup'):lambda:remap(prepare(body.get('input')),body.get('positions')),
        ('POST','/positions'):lambda:broker.via_positions(body),
        ('POST','/desk/open'):lambda:desk.open(body),
        ('POST','/desk/packet'):lambda:desk.packet(body),
        ('POST','/desk/deadline'):lambda:desk.deadline(body),
        ('GET','/desk/state'):lambda:desk.state(client,job),
        ('GET','/desk/claims'):lambda:desk.claim_report(client,job),
        ('GET','/desk/identity'):lambda:desk.canonical_identity(client,job),
    }
    operation = operations.get((method,path))
    if operation:
        return 200,operation()
    allowed = sorted(verb for verb,endpoint in operations if endpoint==path)
    return (405,{'status':'method','allowed':allowed}) if allowed else (404,{'status':'no-route'})
