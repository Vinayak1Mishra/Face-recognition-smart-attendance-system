import os
import sys
import tempfile
from pathlib import Path

DB = Path(tempfile.gettempdir()) / "attendai_pytest.db"
if DB.exists():
    DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["DEMO_MODE"] = "false"
for k in ("RESEND_API_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD", "STAFF_ACCESS_CODE", "VERCEL"):
    os.environ.pop(k, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, pw):
    r = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture(scope="session")
def teacher(client):
    return _login(client, "teacher@attendai.demo", "Teacher@123")


@pytest.fixture(scope="session")
def admin(client):
    return _login(client, "admin@attendai.demo", "Admin@123")
