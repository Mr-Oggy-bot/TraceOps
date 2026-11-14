"""Bounded role-specific SQLAlchemy engines; SQL parameters are never logged."""
from __future__ import annotations
from functools import lru_cache
import os
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL


@lru_cache
def engine(role: str = "api") -> Engine:
    if role not in {"api", "worker", "reader", "admin"}:
        raise ValueError("unknown_database_role")
    password = os.environ[f"DB_{role.upper()}_PASSWORD"]
    user = "postgres" if role == "admin" else f"traceops_{role}"
    return create_engine(URL.create("postgresql+psycopg", username=user, password=password,
        host=os.getenv("DB_HOST", "db"), database=os.getenv("DB_NAME", "traceops")),
        pool_size=2, max_overflow=0, pool_timeout=3, pool_pre_ping=True,
        hide_parameters=True, connect_args={"connect_timeout": 3,
        "options": "-c statement_timeout=5000 -c lock_timeout=2000"})


def query_one(connection, statement: str, **args):
    return connection.execute(text(statement), args).mappings().first()
