from app.models import Enquiry

VALID = {
    "business_name": "Mama Njeri Fashions",
    "contact_person": "Njeri Kamau",
    "email": "njeri@example.com",
    "phone": "+254 700 000 000",
    "business_type": "Retail",
    "needs": "Answer customer questions on WhatsApp and take orders.",
}


def test_valid_enquiry_is_stored(client, db_session) -> None:
    response = client.post("/api/v1/enquiries", json=VALID)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "received" and body["reference"]
    stored = db_session.get(Enquiry, body["reference"])
    assert stored.phone == "+254700000000"
    assert stored.status == "new"


def test_honeypot_is_accepted_but_not_stored(client, db_session) -> None:
    response = client.post("/api/v1/enquiries", json={**VALID, "website": "http://spam.example"})

    assert response.status_code == 202
    assert response.json()["reference"] is None
    assert db_session.query(Enquiry).count() == 0


def test_invalid_email_and_phone_are_rejected(client) -> None:
    assert client.post("/api/v1/enquiries", json={**VALID, "email": "nope"}).status_code == 422
    assert client.post("/api/v1/enquiries", json={**VALID, "phone": "abc"}).status_code == 422


def test_unknown_fields_are_rejected(client) -> None:
    assert client.post("/api/v1/enquiries", json={**VALID, "role": "admin"}).status_code == 422


def test_rate_limit_returns_429_with_retry_after(client) -> None:
    statuses = [client.post("/api/v1/enquiries", json=VALID).status_code for _ in range(6)]

    assert statuses[:5] == [202] * 5
    assert statuses[5] == 429
    assert client.post("/api/v1/enquiries", json=VALID).headers["retry-after"]


def test_returns_503_when_database_not_configured() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    app.dependency_overrides.clear()
    response = TestClient(app).post("/api/v1/enquiries", json=VALID)
    assert response.status_code == 503


def test_ready_reports_unavailable_without_database() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/ready").status_code == 503
