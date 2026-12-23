"""Bounded role-specific SQLAlchemy engines; SQL parameters are never logged."""
from __future__ import annotations
from functools import lru_cache
import os
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy import event
from sqlalchemy.pool import QueuePool
import time


class MeasuredPool(QueuePool):
    def _do_get(self):
        from app.telemetry import span
        started=time.monotonic()
        with span('db.pool',operation='checkout') as current:
            try: return super()._do_get()
            finally: current.set_attribute('pool_wait_ms',round((time.monotonic()-started)*1000,3))


@lru_cache
def engine(role: str = "api") -> Engine:
    if role not in {"api", "worker", "reader", "admin"}:
        raise ValueError("unknown_database_role")
    password = os.environ[f"DB_{role.upper()}_PASSWORD"]
    user = "postgres" if role == "admin" else f"traceops_{role}"
    value = create_engine(URL.create("postgresql+psycopg", username=user, password=password,
        host=os.getenv("DB_HOST", "db"), database=os.getenv("DB_NAME", "traceops")),
        pool_size=2, max_overflow=0, pool_timeout=3, pool_pre_ping=True,poolclass=MeasuredPool,
        hide_parameters=True, connect_args={"connect_timeout": 3,
        "options": "-c statement_timeout=5000 -c lock_timeout=2000"})
    @event.listens_for(value,'before_cursor_execute')
    def before(connection,cursor,statement,parameters,context,many):
        from app.telemetry import span
        operation=statement.lstrip().split(None,1)[0].upper() if statement.strip() else 'OTHER'
        if operation not in {'SELECT','INSERT','UPDATE','DELETE','CREATE','ALTER','GRANT','REVOKE'}: operation='OTHER'
        context.traceops_span=span('sql',role=role,operation=operation)
        context.traceops_span.__enter__()
    @event.listens_for(value,'after_cursor_execute')
    def after(connection,cursor,statement,parameters,context,many):
        manager=getattr(context,'traceops_span',None)
        if manager: manager.__exit__(None,None,None); context.traceops_span=None
    @event.listens_for(value,'handle_error')
    def failed(context):
        execution=context.execution_context
        manager=getattr(execution,'traceops_span',None)
        if manager:
            manager.__exit__(RuntimeError,RuntimeError('sql_failed'),None)
            execution.traceops_span=None
    return value


def query_one(connection, statement: str, **args):
    return connection.execute(text(statement), args).mappings().first()
