"""Which connections a SQLite engine shares.

The board loads account, missions and habits at once. With one shared
connection behind a FILE database those requests read each other's
half-finished rows and one of them failed at random.
"""
import pytest
from sqlalchemy.pool import StaticPool

from database import create_engine_from_url


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:"])
def test_memory_shares_one_connection(url):
    # Each new connection would otherwise open its own empty database.
    assert isinstance(create_engine_from_url(url).pool, StaticPool)


def test_a_file_does_not(tmp_path):
    engine = create_engine_from_url(f"sqlite:///{tmp_path}/board.db")
    assert not isinstance(engine.pool, StaticPool)
    with engine.connect() as one, engine.connect() as two:
        assert one.connection.dbapi_connection is not two.connection.dbapi_connection
