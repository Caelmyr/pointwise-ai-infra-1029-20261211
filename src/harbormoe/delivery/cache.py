import json

from .contracts import Reply

_TABLE = '''
CREATE TABLE IF NOT EXISTS responses (
    client TEXT NOT NULL, job TEXT NOT NULL, revision INTEGER NOT NULL,
    digest TEXT NOT NULL, output TEXT NOT NULL, PRIMARY KEY(client,job,revision)
) WITHOUT ROWID;
'''


class Replies:
    def __init__(self, database):
        self.db = database
        self.db.executescript(_TABLE)

    def put(self, client, key, value):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            select = 'SELECT MAX(revision) FROM responses WHERE client=? AND job=?'
            current = self.db.execute(select,(client,key)).fetchone()[0] or 0
            reply = Reply(client,key,current+1,value.identity,value.document())
            self.db.execute('INSERT INTO responses VALUES (?, ?, ?, ?, ?)',
                            (client,key,reply.revision,reply.identity,json.dumps(reply.result,allow_nan=False)))
        return reply

    def get(self, client, key, revision=None):
        query = 'SELECT revision,digest,output FROM responses WHERE client=? AND job=?'
        arguments = (client,key)
        if revision is not None:
            query += ' AND revision=?'
            arguments += (revision,)
        query += ' ORDER BY revision DESC LIMIT 1'
        row = self.db.execute(query,arguments).fetchone()
        if row is None:
            raise KeyError(key)
        edition,digest,raw = row
        return Reply(client,key,edition,digest,json.loads(raw))

    def past(self, client, key, limit):
        rows = self.db.execute('SELECT revision,digest,output FROM responses WHERE client=? AND job=? ORDER BY revision DESC LIMIT ?',
                               (client,key,limit))
        return [Reply(client,key,edition,digest,json.loads(raw)) for edition,digest,raw in rows]

    def jobs(self, client):
        return dict(self.db.execute('SELECT job, MAX(revision) FROM responses WHERE client=? GROUP BY job ORDER BY job',(client,)))
