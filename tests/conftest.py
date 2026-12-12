"""Tests never touch a real database.

The tests reset the demo shop and delete every other shop. So they ignore DATABASE_URL (which may
point at the live Neon database) and run on a throw-away SQLite file. To run them on PostgreSQL,
point TEST_DATABASE_URL at an EMPTY database made only for tests:

    TEST_DATABASE_URL=postgresql://.../kvtest python -m pytest -q tests
"""
import os
import tempfile

_live = os.environ.pop("DATABASE_URL", None)
if os.environ.get("TEST_DATABASE_URL"):
    if _live and os.environ["TEST_DATABASE_URL"].strip() == _live.strip():
        raise SystemExit("TEST_DATABASE_URL is the same as DATABASE_URL: the tests would wipe your real shops. "
                         "Use a separate, empty database for tests.")
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
# the tests expect the one shared demo shop (id 1); per-visitor demo shops have their own test
os.environ["DEMO_PER_VISITOR"] = "false"
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="kv-tests-"), "test.db")
