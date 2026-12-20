import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from compere.main import app
from compere.modules.comparison import export_preference_pairs
from compere.modules.database import Base, get_db
from compere.modules.models import Comparison, Entity


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        app.dependency_overrides[get_db] = lambda: session
        try:
            yield session
        finally:
            del app.dependency_overrides[get_db]
    engine.dispose()


def test_export_preference_pairs(db):
    timestamp = datetime(2026, 1, 2, 12, 30)
    db.add_all(
        [
            Entity(id=1, name="First", description="Café\nau lait"),
            Entity(id=2, name="Second", description=""),
            Comparison(id=1, entity1_id=1, entity2_id=2, selected_entity_id=1, created_at=timestamp),
            Comparison(id=2, entity1_id=1, entity2_id=2, selected_entity_id=2, created_at=timestamp),
        ]
    )
    db.commit()

    prompt = "Which answer?"
    pairs = export_preference_pairs(db, prompt)
    assert pairs == [
        {
            "prompt": prompt,
            "chosen": "Café\nau lait",
            "rejected": "Second",
            "chosen_id": 1,
            "rejected_id": 2,
            "created_at": timestamp.isoformat(),
        },
        {
            "prompt": prompt,
            "chosen": "Second",
            "rejected": "Café\nau lait",
            "chosen_id": 2,
            "rejected_id": 1,
            "created_at": timestamp.isoformat(),
        },
    ]

    response = TestClient(app).get("/comparisons/export", params={"format": "jsonl", "prompt": prompt})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.content.endswith(b"\n")
    assert [json.loads(line) for line in response.iter_lines()] == pairs


def test_export_preserves_comparison_when_entity_is_missing(db):
    db.add(Entity(id=1, name="Remaining"))
    db.add(Comparison(entity1_id=1, entity2_id=2, selected_entity_id=1))
    db.commit()

    pair = TestClient(app).get("/comparisons/export").json()
    assert pair["prompt"] == ""
    assert pair["chosen"] == "Remaining"
    assert pair["rejected"] == ""
    assert pair["rejected_id"] == 2


def test_export_empty(db):
    assert export_preference_pairs(db) == []
    response = TestClient(app).get("/comparisons/export")
    assert response.status_code == 200
    assert response.content == b""


def test_export_rejects_unknown_format(db):
    assert TestClient(app).get("/comparisons/export?format=csv").status_code == 422
