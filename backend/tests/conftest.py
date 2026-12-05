import os
import sys
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="auditpilot-test-"))
os.environ["AUDITPILOT_DB_PATH"] = str(TMP / "test.db")
os.environ["ANTHROPIC_API_KEY"] = ""          # tests never call the real API
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))

from app import config  # noqa: E402

config.INDEX_DIR = TMP / "index"
from app.rag import retrieval  # noqa: E402

retrieval.INDEX_FILE = config.INDEX_DIR / "policy_index.pkl"
from app.database import db, seed  # noqa: E402


@pytest.fixture()
def fresh_db():
    """A newly seeded database for each test that changes state."""
    seed.reset_database()
    yield
    from app.services import llm
    llm.set_client(None)


@pytest.fixture()
def conn(fresh_db):
    c = db.connect()
    yield c
    c.close()


@pytest.fixture()
def scope(conn):
    from app.tools.context import load_scope
    return load_scope(conn, "ENG-001")
