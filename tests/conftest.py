import os
import uuid

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

os.environ.setdefault(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/test_permissions"
)
os.environ.setdefault(
    "ENCRYPTION_KEY", "zGY2f8v3wZ4v1z6b1wqQK8m2c9y3h7T5aQwE1rT2Yy8="
)

from app.models import Tenant  # noqa: E402,F401 — imported so it's registered before fixtures use it

# NOTE: this test suite expects the schema to already exist in the target
# database, i.e. `alembic upgrade head` has been run against DATABASE_URL
# before pytest (see README > Running tests). It deliberately does NOT
# create/drop tables itself: doing so against a database that already has
# the full migrated schema applied causes foreign-key errors when dropping
# only a subset of tables (e.g. dropping database_connections while
# query_executions/files still reference it). Always migrate first.


@pytest.fixture(scope="session")
def engine():
    return create_engine(os.environ["DATABASE_URL"])


@pytest.fixture()
def db(engine):
    """
    One outer transaction per test, rolled back at the end. Route code
    under test (e.g. database_connections routes) calls `db.commit()` as
    it would in production, so a plain "begin + yield + rollback" isn't
    enough — a real commit() would end the outer transaction early and
    leak data into the test database.

    Standard SQLAlchemy testing pattern: run the session inside a SAVEPOINT
    (begin_nested). When app code calls commit(), it only releases the
    SAVEPOINT; a listener immediately opens a new one. The real outer
    transaction is only ever rolled back here, so nothing app code does
    can make data outlive the test.
    """
    connection = engine.connect()
    outer_transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()
    session.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess, trans):
        if trans.nested and not trans._parent.nested:
            sess.begin_nested()

    yield session

    session.close()
    outer_transaction.rollback()
    connection.close()


@pytest.fixture()
def tenant(db):
    t = Tenant(id=uuid.uuid4(), name="Acme", code=f"acme-{uuid.uuid4().hex[:8]}")
    db.add(t)
    db.flush()
    return t
