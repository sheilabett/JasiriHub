import httpx
import pytest

from app import notifications
from app.config import settings

VALID = {
    "business_name": "Mama Njeri Fashions\nBcc: evil@example.com",
    "contact_person": "Njeri Kamau",
    "email": "njeri@example.com",
    "phone": "+254700000000",
    "business_type": "Retail",
    "needs": "Answer customer questions on WhatsApp.",
}


@pytest.fixture()
def email_enabled(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", "re_test_key")
    monkeypatch.setattr(settings, "notify_email_to", "owner@example.com")


@pytest.fixture()
def sent(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json={"id": "x"})

    monkeypatch.setattr(notifications.httpx, "post", fake_post)
    return calls


def test_email_sent_for_new_enquiry(client, email_enabled, sent) -> None:
    assert client.post("/api/v1/enquiries", json=VALID).status_code == 202

    assert len(sent) == 1
    url, kwargs = sent[0]
    body = kwargs["json"]
    assert url == notifications.RESEND_URL
    assert kwargs["headers"]["Authorization"] == "Bearer re_test_key"
    assert body["to"] == ["owner@example.com"]
    assert body["reply_to"] == "njeri@example.com"
    assert "\n" not in body["subject"]  # no header-style injection via the business name
    assert "+254700000000" in body["text"]


def test_no_email_for_honeypot(client, email_enabled, sent) -> None:
    client.post("/api/v1/enquiries", json={**VALID, "website": "http://spam"})

    assert sent == []


def test_no_email_when_not_configured(client, sent) -> None:
    assert client.post("/api/v1/enquiries", json=VALID).status_code == 202

    assert sent == []


def test_provider_failure_does_not_break_the_form(client, email_enabled, monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(notifications.httpx, "post", boom)

    response = client.post("/api/v1/enquiries", json=VALID)

    assert response.status_code == 202 and response.json()["reference"]


def test_provider_rejection_does_not_break_the_form(client, email_enabled, monkeypatch) -> None:
    monkeypatch.setattr(notifications.httpx, "post", lambda *a, **k: httpx.Response(403, json={}))

    assert client.post("/api/v1/enquiries", json=VALID).status_code == 202


def test_log_never_contains_personal_data(client, email_enabled, monkeypatch, caplog) -> None:
    monkeypatch.setattr(notifications.httpx, "post", lambda *a, **k: httpx.Response(403, json={}))
    caplog.set_level("INFO")

    client.post("/api/v1/enquiries", json=VALID)

    assert "njeri@example.com" not in caplog.text and "+254700000000" not in caplog.text
