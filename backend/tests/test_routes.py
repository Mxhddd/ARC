import importlib
import os
import sys
from pathlib import Path

import pytest

try:  # pragma: no cover - optional dependency guard
    from fastapi.testclient import TestClient
except ModuleNotFoundError as exc:  # pragma: no cover
    pytest.skip(str(exc), allow_module_level=True)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def test_client(tmp_path, monkeypatch):
    monkeypatch.setenv("GHOSTHAND_DATA_DIR", str(tmp_path))
    if "ghosthand.main" in sys.modules:
        importlib.reload(sys.modules["ghosthand.main"])
    else:
        import ghosthand.main  # noqa: F401
    import ghosthand.main as main
    importlib.reload(main)
    with TestClient(main.app) as client:
        yield client


def test_settings_toggle_and_fix_step(test_client):
    response = test_client.get("/settings")
    assert response.status_code == 200
    assert response.json()["auto_update_enabled"] is False

    update = test_client.post("/settings", json={"auto_update_enabled": True})
    assert update.status_code == 200
    assert update.json()["auto_update_enabled"] is True

    fix = test_client.post(
        "/executor/fix-step",
        json={
            "step_id": "btn",
            "payload": {"semantic_score": 0.8, "semantic_labels": ["save"]},
            "prompts": ["Save"],
        },
    )
    assert fix.status_code == 200
    body = fix.json()
    assert body["candidates"]


def test_recipe_import_export_cycle(test_client):
    create = test_client.post(
        "/recipes",
        json={
            "name": "Demo",
            "version": "1.0.0",
            "json": "{}",
        },
    )
    assert create.status_code == 200
    recipe_id = create.json()["id"]

    export = test_client.get(f"/recipes/{recipe_id}/export")
    assert export.status_code == 200
    bundle = export.json()
    assert bundle["name"] == "Demo"

    bundle["name"] = "Imported"
    imported = test_client.post("/recipes/import", json=bundle)
    assert imported.status_code == 200
    assert imported.json()["name"] == "Imported"

    search = test_client.get("/recipes/search", params={"query": "import"})
    assert search.status_code == 200
    results = search.json()
    assert any(result["name"] == "Imported" for result in results)


def test_describe_endpoint_returns_confidence(test_client):
    response = test_client.post(
        "/planner/describe",
        json={"goal": "switch tab and copy first item", "context": {"apps": ["Browser"]}},
    )
    assert response.status_code == 200
    payload = response.json()
    assert "confidence" in payload
    assert isinstance(payload["assumptions"], list)
    assert payload["actions"]
