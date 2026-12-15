import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.config import settings
from app.models import Message, OutboxEvent, WebhookEvent
from app.whatsapp import client as wa_client
from app.whatsapp import worker
from app.whatsapp.client import MetaCloudClient, SendResult
from tests.wa_helpers import connect, message_payload, post

NUM = "100000000000001"
_n = iter(range(10_000))


@pytest.fixture()
def shop(env, monkeypatch):
    monkeypatch.setattr(settings, "event_max_attempts", 3)
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    connect(env, "shop-a", NUM)
    return env


def receive(env, text="hi", phone="254711000001", num=NUM):
    post(env, message_payload(num, phone, text, f"wamid.w{next(_n)}"))


def make_due(env, model):
    with env.admin() as db:
        for row in db.query(model).filter(model.status == "pending").all():
            row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()


class Flaky:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def send_text(self, *args):
        self.calls += 1
        return self.result


def test_transient_send_failure_backs_off_then_parks_and_marks_the_message_failed(shop, monkeypatch):
    flaky = Flaky(SendResult(False, retryable=True, error_code="transport"))
    monkeypatch.setattr(worker, "get_client", lambda: flaky)
    receive(shop)
    worker.run_once(shop.factory)  # inbound handled, first send attempt fails
    [job] = shop.rows(OutboxEvent)
    assert job.status == "pending" and job.attempts == 1
    assert job.next_attempt_at.replace(tzinfo=UTC) > datetime.now(UTC) + timedelta(seconds=5)  # backed off

    worker.run_once(shop.factory)  # not due yet: no new attempt
    assert flaky.calls == 1

    for expected in (2, 3):
        make_due(shop, OutboxEvent)
        worker.run_once(shop.factory)
        assert shop.rows(OutboxEvent)[0].attempts == expected
    job = shop.rows(OutboxEvent)[0]
    assert job.status == "parked" and "transport" in job.last_error
    message = shop.rows(Message, direction="out")[0]
    assert message.status == "failed" and message.error_code == "transport"
    worker.run_once(shop.factory)
    assert flaky.calls == 3  # parked work is not retried forever


def test_permanent_provider_error_is_parked_immediately(shop, monkeypatch):
    flaky = Flaky(SendResult(False, retryable=False, error_code="131047"))
    monkeypatch.setattr(worker, "get_client", lambda: flaky)
    receive(shop)
    worker.run_once(shop.factory)
    assert shop.rows(OutboxEvent)[0].status == "parked" and flaky.calls == 1
    assert shop.rows(Message, direction="out")[0].error_code == "131047"


def test_a_poison_inbound_event_is_parked_without_blocking_other_businesses(shop):
    shop.tenant("shop-b")
    connect(shop, "shop-b", "100000000000002")
    with shop.admin() as db:
        from app.models import Tenant

        tid = db.query(Tenant).filter_by(slug="shop-a").one().id
        db.add(
            WebhookEvent(
                provider_event_id="poison",
                event_type="message",
                phone_number_id=NUM,
                tenant_id=tid,
                payload={"message": {}},
                status="pending",
            )
        )
        db.commit()
    receive(shop, num="100000000000002", phone="254722000002")
    worker.run_once(shop.factory)
    ok = [m for m in shop.rows(Message, direction="in")]
    assert len(ok) == 1  # shop-b's message went through
    poison = shop.rows(WebhookEvent, provider_event_id="poison")[0]
    assert poison.status == "pending" and poison.attempts == 1 and "KeyError" in poison.last_error

    for _ in range(2):
        make_due(shop, WebhookEvent)
        worker.run_once(shop.factory)
    poison = shop.rows(WebhookEvent, provider_event_id="poison")[0]
    assert poison.status == "parked" and poison.attempts == 3


def test_messages_for_one_number_are_processed_in_order(shop):
    receive(shop, "first")
    receive(shop, "second")
    with shop.admin() as db:  # make the first event fail once so ordering matters
        first = db.query(WebhookEvent).order_by(WebhookEvent.received_at).first()
        first.payload = {"message": {}}
        db.commit()
    worker.run_once(shop.factory)
    # the broken first event is waiting to retry, so the second must not overtake it
    assert shop.rows(Message, direction="in") == []
    with shop.admin() as db:  # operator fixes/parks the poison event: the queue moves on
        db.query(WebhookEvent).filter_by(status="pending").order_by(
            WebhookEvent.received_at
        ).first().status = "parked"
        db.commit()
    worker.run_once(shop.factory)
    assert [m.body for m in shop.rows(Message, direction="in")] == ["second"]


def test_work_leased_by_a_crashed_worker_is_picked_up_again(shop):
    receive(shop)
    with shop.admin() as db:
        ev = db.query(WebhookEvent).one()
        ev.status, ev.lease_until, ev.attempts = "processing", datetime.now(UTC) - timedelta(seconds=5), 1
        db.commit()
    worker.run_once(shop.factory)
    assert shop.rows(WebhookEvent)[0].status == "processed" and len(shop.rows(Message, direction="in")) == 1


def test_work_with_a_live_lease_is_left_alone(shop):
    receive(shop)
    with shop.admin() as db:
        ev = db.query(WebhookEvent).one()
        ev.status, ev.lease_until = "processing", datetime.now(UTC) + timedelta(seconds=50)
        db.commit()
    assert worker.run_once(shop.factory) == 0
    assert shop.rows(Message) == []


def test_suspended_tenant_events_are_ignored_not_answered(shop):
    receive(shop)
    with shop.admin() as db:
        from app.models import Tenant

        db.query(Tenant).filter_by(slug="shop-a").one().status = "suspended"
        db.commit()
    worker.run_once(shop.factory)
    assert shop.rows(Message) == [] and shop.rows(WebhookEvent)[0].status == "ignored"


def test_an_expired_trial_is_ignored_like_a_suspended_business(shop):
    receive(shop)
    with shop.admin() as db:
        from app.models import Tenant

        tenant = db.query(Tenant).filter_by(slug="shop-a").one()
        tenant.billing_mode = "trial"
        tenant.trial_ends_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    worker.run_once(shop.factory)
    assert shop.rows(Message) == [] and shop.rows(WebhookEvent)[0].status == "ignored"


def test_two_workers_at_once_never_double_process(shop):
    if not shop.postgres:
        pytest.skip("needs real concurrent transactions (FOR UPDATE SKIP LOCKED)")
    # the ordering rule serialises one number, so spread across several numbers/tenants
    nums = []
    for i in range(6):
        slug = f"shop-c{i}"
        shop.tenant(slug)
        connect(shop, slug, f"2000000000000{i}")
        nums.append(f"2000000000000{i}")
    for num in nums:
        receive(shop, num=num, phone="254733000003")
    threads = [
        threading.Thread(target=lambda: [worker.run_once(shop.factory) for _ in range(3)]) for _ in range(3)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(shop.rows(Message, direction="in")) == 6
    assert len(shop.rows(Message, direction="out")) == 6
    assert len(shop.rows(OutboxEvent)) == 6
    assert all(e.status == "processed" for e in shop.rows(WebhookEvent))


def test_retention_purges_old_raw_payloads_only(shop):
    receive(shop, "keep me")
    worker.run_once(shop.factory)
    with shop.admin() as db:
        ev = db.query(WebhookEvent).one()
        ev.received_at = datetime.now(UTC) - timedelta(days=45)
        db.commit()
    with shop.factory() as db:
        assert worker.purge_old_events(db, days=30) == 1
    ev = shop.rows(WebhookEvent)[0]
    assert ev.payload == {} and ev.status == "purged"
    assert shop.rows(Message, direction="in")  # the conversation itself is untouched


# ---- the real Meta client (no network: httpx is stubbed) -----------------------------------------
@pytest.mark.parametrize(
    ("response", "ok", "retryable", "code"),
    [
        (httpx.Response(200, json={"messages": [{"id": "wamid.OUT"}]}), True, False, None),
        (httpx.Response(429, json={"error": {"code": 80007}}), False, True, "80007"),
        (httpx.Response(503, json={}), False, True, "503"),
        (httpx.Response(400, json={"error": {"code": 131030}}), False, False, "131030"),
        (httpx.Response(401, json={"error": {"code": 190}}), False, False, "190"),
        (httpx.Response(200, json={"unexpected": True}), False, False, "bad_response"),
    ],
)
def test_meta_client_classifies_responses(monkeypatch, response, ok, retryable, code):
    captured = {}

    def fake_post(url, json, headers, timeout):
        captured.update(url=url, json=json, auth=headers["Authorization"])
        return response

    monkeypatch.setattr(wa_client.httpx, "post", fake_post)
    result = MetaCloudClient().send_text("123456", "TOKEN123", "+254711000001", "hello")
    assert (result.ok, result.retryable, result.error_code) == (ok, retryable, code)
    assert captured["url"].endswith("/123456/messages") and captured["auth"] == "Bearer TOKEN123"
    assert captured["json"]["to"] == "254711000001" and captured["json"]["text"]["body"] == "hello"
    if ok:
        assert result.provider_message_id == "wamid.OUT"


def test_meta_client_network_errors_are_retryable(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(wa_client.httpx, "post", boom)
    result = MetaCloudClient().send_text("1", "T", "+254711000001", "x")
    assert result.retryable and result.error_code == "transport"


def test_dry_run_is_the_default_and_live_must_be_chosen(monkeypatch):
    assert isinstance(wa_client.get_client(), wa_client.DryRunClient)
    monkeypatch.setattr(settings, "whatsapp_send_mode", "live")
    assert isinstance(wa_client.get_client(), MetaCloudClient)
    monkeypatch.setattr(settings, "whatsapp_send_mode", "anything-else")
    assert isinstance(wa_client.get_client(), wa_client.DryRunClient)
