import hmac
import json
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    STUDIO_DATA=tmp.name,
    ALLOW_TEST_PAYMENTS="1",
    DATABASE_URL=os.getenv("TEST_DATABASE_URL", "")
    if os.getenv("TEST_DATABASE_URL", "").startswith("postgresql+psycopg://")
    else "",
    RAZORPAY_ACCOUNT="acc_test",
    RAZORPAY_WEBHOOK_SECRET="test_secret",
    RAZORPAY_KEY_ID="rzp_test_dummy",
    RAZORPAY_KEY_SECRET="dummy",
)
import studio as s  # noqa: E402

original_limit = s.limit

inquiry = dict(
    kind="quote",
    brand="Wave",
    email="hi@example.com",
    service="Single ad",
    message="Launch a portable speaker",
    consent=True,
)


@pytest.fixture
def api(monkeypatch):
    if s.engine.dialect.name == "postgresql":
        schema = "test_" + uuid.uuid4().hex
        with s.engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        monkeypatch.setattr(
            s, "engine", s.engine.execution_options(schema_translate_map={None: schema})
        )
    else:
        monkeypatch.setattr(
            s, "engine", s.database(f"sqlite:///{tmp.name}/{s.uid()}.db")
        )
    s.Base.metadata.create_all(s.engine)
    monkeypatch.setattr(s, "limit", lambda *args: None)
    try:
        with TestClient(s.app) as c:
            yield c
    finally:
        if s.engine.dialect.name == "postgresql":
            with s.engine.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")


def submit(api, **changes):
    data = {**inquiry, **changes}
    data["request_id"] = s.uid()
    r = api.post("/api/requests", json=data)
    assert r.status_code == 201, r.text
    assert api.post("/api/requests", json=data).json() == r.json()
    return r.json()["id"]


def test_input(api):
    for change in [
        dict(consent=False),
        dict(email="broken"),
        dict(paid=True),
        dict(message=" "),
        dict(url="file:///foo"),
        dict(company_fax="bot"),
    ]:
        assert (
            api.post(
                "/api/requests", json={**inquiry, "request_id": s.uid(), **change}
            ).status_code
            == 422
        )
    for k in ("quote", "call", "support", "refund"):
        assert submit(api, kind=k)
    assert api.get("/api/requests").status_code in (404, 405)
    assert api.get("/api/project").status_code == 401


@pytest.fixture
def project(api, monkeypatch):
    ref = submit(api)
    token = s.quote(
        ref,
        12000,
        "INR",
        "One vertical commercial, rights, fees, deadline and terms",
        1,
    )
    api.headers["Authorization"] = "Bearer " + token

    def provider(method, route, body=None):
        if method == "POST":
            return dict(id="plink_1", short_url="https://rzp.io/test")
        if route.startswith("payment_links/"):
            return dict(
                id="plink_1",
                amount=12000,
                amount_paid=12000,
                currency="INR",
                status="paid",
                reference_id=ref,
                payments=[dict(payment_id="pay_1", status="captured")],
            )
        return dict(
            id="pay_1",
            order_id="order_1",
            amount=12000,
            currency="INR",
            status="captured",
            captured=True,
            amount_refunded=0,
        )

    monkeypatch.setattr(s, "provider", provider)
    assert api.post("/api/checkout").status_code == 409
    assert api.post("/api/accept").is_success
    assert api.post("/api/checkout").json()["url"] == "https://rzp.io/test"
    assert api.post("/api/checkout").is_success
    return ref


def upload(ref, version=1):
    root = Path(tmp.name)
    a = root / "preview.mp4"
    b = root / "master.mp4"
    a.write_bytes(b"watermarked" + bytes([version]))
    b.write_bytes(b"clean" + bytes([version]))
    s.publish(ref, "Wave", a, b)


def event(
    api, kind="payment_link.paid", eid="event1", bad=False, account="acc_test", **fields
):
    payload = dict(
        payment_link=dict(entity=dict(id="plink_1")),
        payment=dict(
            entity=dict(
                id="pay_1",
                order_id="order_1",
                amount=12000,
                currency="INR",
                status="captured",
            )
            | fields
        ),
        refund=dict(entity=dict(payment_id="pay_1")),
        dispute=dict(entity=dict(payment_id="pay_1")),
    )
    body = json.dumps(dict(event=kind, account_id=account, payload=payload)).encode()
    sig = hmac.digest(b"test_secret", body, "sha256").hex()
    return api.post(
        "/api/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": "fake" if bad else sig,
            "X-Razorpay-Event-Id": eid,
        },
    )


def test_fulfillment(api, project):
    with pytest.raises(ValueError):
        s.publish(project, "Other", Path("x"), Path("y"))
    upload(project)
    assert api.get("/api/preview").content == b"watermarked\1"
    assert api.get("/api/master").status_code == 403
    assert event(api).is_success and event(api).is_success
    assert api.get("/api/master").status_code == 403
    assert api.post("/api/review", json={"version": 1, "approve": True}).is_success
    assert api.get("/api/master").content == b"clean\1"
    assert event(api, "refund.processed", "event2").is_success
    assert event(api, eid="event3").is_success
    assert api.get("/api/master").status_code == 403


def test_checks(api, project, monkeypatch):
    upload(project)
    api.post("/api/review", json={"version": 1, "approve": True})
    for fields in [
        dict(bad=True),
        dict(account="other"),
        dict(amount=300),
        dict(currency="USD"),
        dict(status="authorized"),
        dict(order_id="order_2"),
    ]:
        assert not event(api, **fields).is_success
        assert api.get("/api/master").status_code == 403
    monkeypatch.setattr(s, "provider", lambda *a: dict(status="failed"))
    assert not event(api).is_success


def test_reviews(api, project):
    upload(project)
    assert api.post(
        "/api/review", json={"version": 1, "approve": False, "notes": "Change CTA"}
    ).is_success
    upload(project, 2)
    assert (
        api.post("/api/review", json={"version": 1, "approve": True}).status_code == 409
    )
    assert (
        api.post(
            "/api/review", json={"version": 2, "approve": False, "notes": "extra"}
        ).status_code
        == 409
    )
    assert api.post("/api/review", json={"version": 2, "approve": True}).is_success
    assert event(api, "payment.dispute.created", "dispute").is_success
    assert event(api).is_success
    assert api.get("/api/master").status_code == 403
    s.rotate(project, 0)
    assert api.get("/api/project").status_code == 401


def test_private_assets_and_expiration(api, project):
    upload(project)
    with s.transaction() as db:
        p = s.staff(db, project)
        asset = p.asset["id"]
        p.expires = s.now() - 1
    assert api.get("/api/preview").status_code == 401
    assert api.get(f"/private/{asset}/master.mp4").status_code == 404
    token = s.rotate(project)
    api.headers["Authorization"] = "Bearer " + token
    assert api.get("/api/preview").status_code == 200
    other = submit(api, brand="Another brand")
    other_token = s.quote(other, 500, "INR", "Other terms", 0)
    assert (
        api.get(
            "/api/preview", headers={"Authorization": "Bearer " + other_token}
        ).status_code
        == 403
    )
    assert api.post("/api/review", json={"approve": True, "version": 1}).is_success
    assert event(api).is_success
    path = s.DATA / asset / "master.mp4"
    path.write_bytes(b"changed")
    assert api.get("/api/master").status_code == 503
    path.unlink()
    assert api.get("/api/master").status_code == 503
    with s.transaction() as db:
        assert not db.scalar(s.select(s.Event).filter_by(kind="MASTER_GRANTED"))


def test_brief_requires_rights_and_acceptance(api):
    ref = submit(api, service="Monthly package")
    api.headers["Authorization"] = "Bearer " + s.quote(
        ref, 1000, "INR", "Monthly terms", 2
    )
    brief = dict(
        product="Speaker",
        audience="Office",
        assets="Shared separately",
        claims="None",
        approver="Shop",
        rights=True,
    )
    assert api.post("/api/brief", json=brief).status_code == 409
    assert api.post("/api/accept").is_success
    assert api.post("/api/brief", json=brief | dict(rights=False)).status_code == 422
    with pytest.raises(ValueError):
        upload(ref)
    assert api.post("/api/brief", json=brief).is_success
    upload(ref)
    assert api.post("/api/brief", json=brief).status_code == 409


def test_concurrent_request(api):
    from concurrent.futures import ThreadPoolExecutor

    data = inquiry | dict(request_id=s.uid())
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: api.post("/api/requests", json=data), range(6))
        )
    assert all(r.status_code == 201 for r in results)
    assert len({r.json()["id"] for r in results}) == 1
    with s.transaction() as db:
        assert (
            len(db.scalars(s.select(s.Event).filter_by(kind="QUOTE_REQUESTED")).all())
            == 1
        )


def test_throttle(api, monkeypatch):
    monkeypatch.setattr(s, "limit", original_limit)
    for _ in range(12):
        assert (
            api.post(
                "/api/requests", json=inquiry | dict(request_id=s.uid())
            ).status_code
            == 201
        )
    assert (
        api.post("/api/requests", json=inquiry | dict(request_id=s.uid())).status_code
        == 429
    )


def test_poisoned_payment_link(api, project, monkeypatch):
    base = s.provider

    def provider(method, route, body=None):
        obj = base(method, route, body)
        if route.startswith("payment_links/"):
            obj.update(order_id="order_wrong")
        return obj

    monkeypatch.setattr(s, "provider", provider)
    assert event(api).status_code == 400


def test_unconfigured(api, monkeypatch):
    ref = submit(api)
    api.headers["Authorization"] = "Bearer " + s.quote(ref, 500, "INR", "Terms", 1)
    assert api.post("/api/accept").is_success
    monkeypatch.delenv("ALLOW_TEST_PAYMENTS")
    assert api.post("/api/checkout").status_code == 503
    assert api.get("/api/project").json()["checkout_enabled"] is False


def test_general_contact_is_readable_by_staff_only(api):
    ref = submit(
        api,
        kind="contact",
        brand="Alex",
        message="How do you handle a two-product launch?",
    )
    with s.transaction() as db:
        request = s.staff(db, ref)
        assert request.state == "OPEN"
        assert request.inquiry["kind"] == "contact"
        assert request.inquiry["email"] == inquiry["email"]
        assert request.inquiry["message"] == "How do you handle a two-product launch?"
    assert (
        api.get("/api/project", headers={"Authorization": "Bearer " + ref}).status_code
        == 401
    )
