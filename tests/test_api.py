import json

import pytest
from fastapi.testclient import TestClient

import app as app_module


@pytest.fixture()
def client(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"stock": {"A": 5}}), encoding="utf-8")
    monkeypatch.setenv("APP_CONFIG", str(cfg))

    # Для каждого теста создаём сервис с исходным остатком товара
    app_module.service = app_module.ReservationService(app_module.load_config())
    return TestClient(app_module.app)


def test_reserve_and_state(client):
    r = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 5})
    assert r.status_code == 201
    assert r.json() == {"id": "r1"}
    s = client.get("/state")
    assert s.status_code == 200
    assert s.json() == {"available": {"A": 0}, "active_ids": ["r1"]}


def test_cancel(client):
    client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 2})
    r = client.delete("/reservations/r1")
    assert r.status_code == 204
    assert r.content == b""
    assert client.get("/state").json() == {"available": {"A": 5}, "active_ids": []}


def test_duplicate_id(client):
    client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 1})
    r = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 1})
    assert r.status_code == 409
    assert r.json() == {"detail": "duplicate_id"}


def test_duplicate_id_after_cancel(client):
    client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 1})
    client.delete("/reservations/r1")
    r = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 1})
    assert r.status_code == 409
    assert r.json() == {"detail": "duplicate_id"}


def test_unknown_sku(client):
    r = client.post("/reservations", json={"id": "r1", "sku": "Z", "quantity": 1})
    assert r.status_code == 404
    assert r.json() == {"detail": "unknown_sku"}


def test_invalid_quantity(client):
    r = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 0})
    assert r.status_code == 422
    assert r.json() == {"detail": "invalid_quantity"}


def test_insufficient_stock(client):
    r = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 6})
    assert r.status_code == 409
    assert r.json() == {"detail": "insufficient_stock"}
    assert client.get("/state").json() == {"available": {"A": 5}, "active_ids": []}


def test_cancel_not_active(client):
    r = client.delete("/reservations/nope")
    assert r.status_code == 404
    assert r.json() == {"detail": "not_active"}


def test_missing_field(client):
    r = client.post("/reservations", json={"id": "r1", "sku": "A"})
    assert r.status_code == 422


def test_bad_json(client):
    r = client.post(
        "/reservations",
        content="{not json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422


def test_check_order_duplicate_before_other(client):
    client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 1})
    r = client.post("/reservations", json={"id": "r1", "sku": "Z", "quantity": 0})
    assert r.status_code == 409
    assert r.json() == {"detail": "duplicate_id"}


def test_control_scenario(client):
    # Проверяем несколько операций подряд, включая ситуацию с нехваткой товара
    r1 = client.post("/reservations", json={"id": "r1", "sku": "A", "quantity": 5})
    assert r1.status_code == 201
    r2 = client.post("/reservations", json={"id": "r2", "sku": "A", "quantity": 1})
    assert r2.status_code == 409
    assert r2.json() == {"detail": "insufficient_stock"}
    assert client.get("/state").json() == {"available": {"A": 0}, "active_ids": ["r1"]}
    d = client.delete("/reservations/r1")
    assert d.status_code == 204
    r2b = client.post("/reservations", json={"id": "r2", "sku": "A", "quantity": 1})
    assert r2b.status_code == 201
    assert client.get("/state").json() == {"available": {"A": 4}, "active_ids": ["r2"]}