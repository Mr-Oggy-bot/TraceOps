"""JSON-only checkpoints: no pickle, object reconstruction or client thread IDs."""
from contextlib import contextmanager
import json
import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from app.db import engine


class JSONSerializer:
    def dumps_typed(self,value):
        return 'json',json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()

    def loads_typed(self,value):
        kind,data=value
        if kind!='json': raise ValueError('unsupported_checkpoint_encoding')
        return json.loads(data)


@contextmanager
def saver(role='worker'):
    url=engine(role).url.set(drivername='postgresql').render_as_string(hide_password=False)
    with psycopg.connect(url,autocommit=True,prepare_threshold=0,options='-c statement_timeout=5000 -c lock_timeout=2000',row_factory=psycopg.rows.dict_row) as connection:
        yield PostgresSaver(connection,serde=JSONSerializer())


def setup() -> None:
    # Only migrator has schema authority. Runtime can write fenced attempt rows.
    with saver('admin') as checkpointer:
        connection=checkpointer.conn
        connection.execute('SELECT pg_advisory_lock(7012)')
        try:
            checkpointer.setup()
            connection.execute('''CREATE OR REPLACE FUNCTION fence_graph_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$
             DECLARE parts text[];
             BEGIN parts=string_to_array(NEW.thread_id,':');
              IF array_length(parts,1)<>2 OR parts[1]!~'^[0-9a-f-]{36}$' OR parts[2]!~'^[1-3]$' THEN
               RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_checkpoint_namespace'; END IF;
              IF NOT EXISTS(SELECT 1 FROM jobs WHERE id=parts[1]::uuid AND generation=parts[2]::integer
               AND kind='investigation' AND state='RUNNING' AND lease_until>clock_timestamp()) THEN
               RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='stale_checkpoint_attempt'; END IF; RETURN NEW;
             END $$''')
            for table in ('checkpoints','checkpoint_blobs','checkpoint_writes'):
                connection.execute(f'REVOKE ALL ON {table} FROM PUBLIC,traceops_api,traceops_reader')
                connection.execute(f'GRANT SELECT,INSERT,UPDATE ON {table} TO traceops_worker')
                name='fence_'+table
                if not connection.execute('SELECT 1 FROM pg_trigger WHERE tgname=%s',(name,)).fetchone():
                    connection.execute(f'CREATE TRIGGER {name} BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION fence_graph_checkpoint()')
            connection.execute('REVOKE ALL ON checkpoint_migrations FROM PUBLIC,traceops_api,traceops_worker,traceops_reader')
        finally: connection.execute('SELECT pg_advisory_unlock(7012)')
