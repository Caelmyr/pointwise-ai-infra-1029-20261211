import json

from .contracts import Plan

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS responses (
    client TEXT NOT NULL, job TEXT NOT NULL, revision INTEGER NOT NULL,
    digest TEXT NOT NULL, output TEXT NOT NULL, PRIMARY KEY(client,job,revision)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS desk_sessions (
    client TEXT NOT NULL, job TEXT NOT NULL, plan TEXT NOT NULL,
    ledger TEXT NOT NULL, sequence INTEGER NOT NULL,
    PRIMARY KEY(client,job)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS desk_claims (
    client TEXT NOT NULL, job TEXT NOT NULL, position INTEGER NOT NULL,
    revision INTEGER NOT NULL, claim TEXT NOT NULL,
    PRIMARY KEY(client,job,position)
) WITHOUT ROWID;
'''


class DeskStore:
    def __init__(self, database):
        self.db = database
        self.db.executescript(_SCHEMA)

    # ---- sessions -------------------------------------------------------

    def load_session(self, client, job):
        row = self.db.execute(
            'SELECT plan,ledger,sequence FROM desk_sessions WHERE client=? AND job=?',
            (client, job),
        ).fetchone()
        if row is None:
            return None
        plan_raw, ledger_raw, sequence = row
        plan = Plan.restore(json.loads(plan_raw))
        ledger = {
            (int(entry[0][0]), str(entry[0][1])): entry[1]
            for entry in json.loads(ledger_raw)
        }
        return plan, ledger, sequence

    def save_session(self, plan, ledger, sequence):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            wire_ledger = [[list(key), value] for key, value in sorted(ledger.items())]
            self.db.execute(
                'INSERT INTO desk_sessions VALUES (?, ?, ?, ?, ?) '
                'ON CONFLICT(client,job) DO UPDATE SET plan=excluded.plan, '
                'ledger=excluded.ledger, sequence=excluded.sequence',
                (plan.client, plan.job, json.dumps(plan.document()),
                 json.dumps(wire_ledger, allow_nan=False), sequence),
            )

    # ---- response ledger ------------------------------------------------

    def next_sequence(self, sequence, count):
        return sequence + count

    # ---- delivery claims ------------------------------------------------

    def load_claims(self, client, job):
        rows = self.db.execute(
            'SELECT position,revision,claim FROM desk_claims WHERE client=? AND job=? ORDER BY position',
            (client, job),
        ).fetchall()
        return {
            position: {'revision': revision, **json.loads(claim)}
            for position, revision, claim in rows
        }

    def save_claims(self, client, job, claims):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for position, claim in claims.items():
                payload = {key: value for key, value in claim.items() if key != 'revision'}
                self.db.execute(
                    'INSERT INTO desk_claims VALUES (?, ?, ?, ?, ?) '
                    'ON CONFLICT(client,job,position) DO NOTHING',
                    (client, job, position, claim['revision'],
                     json.dumps(payload, allow_nan=False)),
                )

    # ---- delivery revisions (client-visible, idempotent) ----------------

    def put_delivery(self, client, job, document, digest):
        """Return the revision carrying digest; identical snapshots reuse revisions."""

        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            existing = self.db.execute(
                'SELECT revision FROM responses WHERE client=? AND job=? AND digest=? ORDER BY revision LIMIT 1',
                (client, job, digest),
            ).fetchone()
            if existing is not None:
                return existing[0], False
            current = self.db.execute(
                'SELECT MAX(revision) FROM responses WHERE client=? AND job=?',
                (client, job),
            ).fetchone()[0] or 0
            revision = current + 1
            self.db.execute(
                'INSERT INTO responses VALUES (?, ?, ?, ?, ?)',
                (client, job, revision, digest, json.dumps(document, allow_nan=False)),
            )
            return revision, True

    def delivery_revision(self, client, job, revision):
        row = self.db.execute(
            'SELECT revision,digest,output FROM responses WHERE client=? AND job=? AND revision=?',
            (client, job, revision),
        ).fetchone()
        if row is None:
            raise KeyError(job)
        edition, digest, raw = row
        return {'client': client, 'job': job, 'revision': edition,
                'identity': digest, 'output': json.loads(raw)}