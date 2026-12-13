import inspect
import json

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import QueuePool, update

from backend import db
from backend.main import app
from backend.records import DATA
from backend.seed import seed, seed_if_missing


def test_queue_has_every_claim_waiting_in_order(client):
    claims = client.get("/api/claims").json()
    expected = [c["claim_id"] for c in json.loads((DATA / "claims.json").read_text())]
    assert [c["claim_id"] for c in claims] == expected
    assert len(claims) == 25
    assert {c["status"] for c in claims} == {"waiting"}
    assert claims[0] == {
        "claim_id": "CLM-1001",
        "customer_name": "Maya Patel",
        "claim_type": "trip_delay",
        "submitted_on": "2026-06-24",
        "amount_claimed": 420.0,
        "status": "waiting",
        "decision": None,
        "payout": None,
    }


def test_seed_leaves_out_the_security_claim(client):
    security = json.loads((DATA / "security" / "claims.json").read_text())
    queue = {c["claim_id"] for c in client.get("/api/claims").json()}
    assert not queue & {c["claim_id"] for c in security}


def test_seed_resets_the_queue(client):
    with db.engine().begin() as conn:
        conn.execute(update(db.claims).values(status="decided"))
    seed()
    assert {c["status"] for c in client.get("/api/claims").json()} == {"waiting"}


def test_seed_if_missing_creates_the_database(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "new.db"))
    seed_if_missing()
    seed_if_missing()
    with TestClient(app) as client:
        assert len(client.get("/api/claims").json()) == 25


def test_claim_in_full(client):
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting"
    assert claim["claim"]["story"].startswith("My flight home from Rome")
    assert len(claim["claim"]["documents"]) == 4
    assert "status" not in claim["claim"]
    assert claim["policy"]["plan"] == "premium"
    assert claim["customer"]["previous_claims"][0]["claim_id"] == "CLM-0412"
    assert claim["decision"] is None
    assert claim["steps"] == []
    assert claim["payment"] is None


def test_unknown_records_are_404(client):
    assert client.get("/api/claims/CLM-9999").status_code == 404
    assert client.get("/api/policies/POL-9999").status_code == 404
    assert client.get("/api/customers/CUS-9999").status_code == 404


def test_policy_and_customer(client):
    assert client.get("/api/policies/POL-2001").json()["travelers"] == ["Maya Patel"]
    assert client.get("/api/customers/CUS-3001").json()["name"] == "Maya Patel"


def test_documents(client):
    assert (
        "## 10. How we work out your payment"
        in client.get("/api/policy-wording").json()["text"]
    )


def test_handlers(client):
    handlers = client.get("/api/handlers").json()
    assert [h["name"] for h in handlers] == [
        "Dana Whitfield",
        "Marcus Oyelaran",
        "Priya Raman",
    ]
    assert handlers[0]["can_approve_over_limit"] is True


def test_every_operation_has_an_id_a_docstring_and_no_optional_inputs():
    routes = [r for r in app.routes if isinstance(r, APIRoute)]
    assert routes
    for route in routes:
        doc = inspect.getdoc(route.endpoint) or ""
        assert route.operation_id, route.path
        assert doc, route.path
        assert "\n" not in doc, route.path
        dependant = route.dependant
        for param in dependant.path_params + dependant.query_params:
            assert param.field_info.is_required(), f"{route.path}: {param.name}"
        for param in dependant.body_params:
            assert param.field_info.is_required(), f"{route.path}: {param.name}"
            model: type[BaseModel] = param.field_info.annotation  # type: ignore[assignment]
            for name, field in model.model_fields.items():
                assert field.is_required(), f"{route.path}: {name}"


def test_the_backend_uses_sqlite_without_a_database_url(client):
    assert db.engine().dialect.name == "sqlite"
    assert str(db.engine().url).endswith("test.db")


def test_the_backend_uses_supabase_with_a_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@pooler.test:5432/db")
    engine = db.engine()
    assert engine.dialect.name == "postgresql"
    assert engine.url.drivername == "postgresql+psycopg"
    assert isinstance(engine.pool, QueuePool)
    assert engine.pool.size() == db.POOL_SIZE
    assert engine.pool._recycle == db.POOL_RECYCLE_SECONDS  # noqa: SLF001
