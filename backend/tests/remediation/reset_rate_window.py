"""Fixture boundary in an isolated verification DB, never production usage."""
from sqlalchemy import text
from app.db import engine
with engine('admin').begin() as c:
    c.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))
print('Isolated test rate window reset; configured limits unchanged.')
