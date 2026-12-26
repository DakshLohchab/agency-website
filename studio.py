"""Frameform storefront and private order service."""

import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import UUID4, BaseModel, ConfigDict, EmailStr, Field, HttpUrl
from sqlalchemy import JSON, create_engine, delete, event, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from starlette.concurrency import run_in_threadpool

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("STUDIO_DATA", ROOT / "private")).resolve()
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
if DATA.is_relative_to(ROOT / "web"):
    raise RuntimeError("Private storage must be outside web")


def database(url):
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def serialized(conn, _):
            conn.isolation_level = None
            conn.execute("PRAGMA busy_timeout=15000")

        @event.listens_for(engine, "begin")
        def immediate(conn):
            conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


engine = database(os.getenv("DATABASE_URL") or f"sqlite:///{DATA}/studio.db")


def uid():
    return str(uuid.uuid4())


def now():
    return int(time.time())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(
    condition,
    status=409,
    message="This step is unavailable. Refresh your project or contact support.",
):
    if not condition:
        raise HTTPException(status, message)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    request_id: Mapped[str] = mapped_column(unique=True)
    created: Mapped[int] = mapped_column(default=now)
    inquiry: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str]
    token: Mapped[str | None] = mapped_column(unique=True)
    expires: Mapped[int] = mapped_column(default=0)
    offer: Mapped[dict | None] = mapped_column(JSON)
    accepted: Mapped[bool] = mapped_column(default=False)
    brief: Mapped[dict | None] = mapped_column(JSON)
    link: Mapped[str | None] = mapped_column(unique=True)
    checkout: Mapped[str | None]
    payment: Mapped[str | None] = mapped_column(unique=True)
    provider_order: Mapped[str | None] = mapped_column(unique=True)
    version: Mapped[int] = mapped_column(default=0)
    approved: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[bool] = mapped_column(default=False)
    asset: Mapped[dict | None] = mapped_column(JSON)
    frozen: Mapped[bool] = mapped_column(default=False)


class Event(Base):
    """Append-only audit and transactional outbox for staff follow-up."""

    __tablename__ = "events"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    created: Mapped[int] = mapped_column(default=now)
    project: Mapped[str | None] = mapped_column(index=True)
    kind: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSON)
    provider_event: Mapped[str | None] = mapped_column(unique=True)
    blocked_payment: Mapped[str | None] = mapped_column(index=True)


class Throttle(Base):
    __tablename__ = "throttle"
    key: Mapped[str] = mapped_column(primary_key=True)
    window: Mapped[int]
    hits: Mapped[int] = mapped_column(default=1)


@contextmanager
def transaction():
    with Session(engine, expire_on_commit=False) as db, db.begin():
        yield db


def log(db, p, kind, **detail):
    db.add(Event(project=p.id, kind=kind, detail=detail))


def lock_key(db, key):
    # SQLite already serializes writers. PostgreSQL also needs a lock for absent rows.
    if engine.dialect.name == "postgresql":
        number = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], signed=True)
        db.execute(select(func.pg_advisory_xact_lock(number)))


def limit(request):
    window = now() // 600
    key = digest(f"{request.client.host}.{window}".encode())
    with transaction() as db:
        db.execute(delete(Throttle).where(Throttle.window < window - 1))
        lock_key(db, key)
        row = db.get(Throttle, key, with_for_update=True)
        if row:
            check(
                row.hits < 12,
                429,
                "Too many requests. Please try again in ten minutes.",
            )
            row.hits += 1
        else:
            db.add(Throttle(key=key, window=window))


@asynccontextmanager
async def lifespan(_):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 131072:
            return JSONResponse({"detail": "Request too large or missing size."}, 413)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Invalid origin."}, 403)
    response = await call_next(request)
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "Cache-Control": "no-store"
            if request.url.path.startswith("/api")
            else "no-cache",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {
            "detail": "Please check the "
            + str(exc.errors()[0]["loc"][-1]).replace("_", " ")
            + " field."
        },
        422,
    )


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Inquiry(Input):
    request_id: UUID4
    kind: Literal["quote", "call", "contact", "support", "refund", "legal", "complaint"]
    brand: str = Field(min_length=1, max_length=120)
    email: EmailStr
    url: HttpUrl | None = None
    service: Literal["Single ad", "Creative bundle", "Monthly package", "Undecided"] = (
        "Undecided"
    )
    message: str = Field(min_length=3, max_length=2000)
    company_fax: Literal[""] = ""
    consent: Literal[True]


@app.post("/api/requests", status_code=201)
def create(data: Inquiry, request: Request):
    limit(request)
    info = data.model_dump(mode="json", exclude={"request_id", "company_fax"})
    check(
        not data.url or not (data.url.username or data.url.password),
        422,
        "Use a public product URL.",
    )
    with transaction() as db:
        key = str(data.request_id)
        lock_key(db, key)
        p = db.scalar(select(Project).filter_by(request_id=key))
        if p:
            check(p.inquiry == info)
        else:
            status = {
                "quote": "QUOTE_REQUESTED",
                "call": "CALL_REQUESTED",
                "support": "OPEN",
                "contact": "OPEN",
            }.get(data.kind, "ESCALATED")
            p = Project(id=uid(), request_id=key, inquiry=info, state=status)
            db.add(p)
            log(db, p, status)
        return {"id": p.id}


def staff(db, ref):
    p = db.get(Project, ref, with_for_update=True)
    if not p:
        raise ValueError("Unknown request")
    return p


def issue(db, p, hours):
    token = secrets.token_urlsafe(32)
    p.token = digest(token.encode())
    p.expires = now() + hours * 3600
    log(db, p, "LINK_ROTATED", expires=p.expires)
    return token


def rotate(ref, hours=168):
    with transaction() as db:
        p = staff(db, ref)
        if not p.offer:
            raise ValueError("Create a quote first")
        return issue(db, p, hours)


def quote(ref, amount, currency, terms, revisions):
    with transaction() as db:
        p = staff(db, ref)
        if (
            p.state not in ("QUOTE_REQUESTED", "CALL_REQUESTED")
            or amount < 100
            or currency not in ("INR", "USD", "EUR", "GBP")
            or revisions < 0
            or not terms.strip()
        ):
            raise ValueError("Invalid terms or state")
        p.offer = dict(
            amount=amount,
            currency=currency,
            terms=terms,
            revisions=revisions,
            version=uid(),
        )
        p.state = "QUOTE_SENT"
        log(db, p, p.state, **p.offer)
        return issue(db, p, 168)


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def publish(ref, brand, preview, master):
    import shutil

    with transaction() as db:
        p = staff(db, ref)
        if (
            p.inquiry["brand"] != brand
            or p.frozen
            or not p.offer
            or (p.version and not p.revision)
        ):
            raise ValueError("Check brand, quote and revision status")
        if p.inquiry["service"] != "Single ad" and not p.brief:
            raise ValueError("Brief required")
        if (
            not preview.stat().st_size
            or not master.stat().st_size
            or filehash(preview) == filehash(master)
        ):
            raise ValueError("Distinct exports required")
        asset = dict(id=uid(), project=ref, brand=brand)
        folder = DATA / asset["id"]
        folder.mkdir(mode=0o700)
        for name, path in (("preview", preview), ("master", master)):
            dest = folder / (name + ".mp4")
            shutil.copyfile(path, dest)
            dest.chmod(0o600)
            asset[name] = filehash(dest)
        p.asset = asset
        p.version += 1
        p.revision = False
        log(db, p, "QC_APPROVED", version=p.version, **asset)


def session():
    with transaction() as db:
        yield db


def auth(db=Depends(session, scope="function"), authorization: str = Header("")):
    check(authorization.startswith("Bearer "), 401, "Use your private project link.")
    p = db.scalar(
        select(Project)
        .filter_by(token=digest(authorization[7:].encode()))
        .with_for_update()
    )
    check(
        p and p.expires > now(),
        401,
        "Link expired or invalid. Contact support for a new link.",
    )
    return p


def ready(p):
    return bool(p.payment and p.accepted and p.approved and not p.frozen and p.asset)


@app.get("/api/project")
def project(p=Depends(auth, scope="function")):
    return dict(
        id=p.id,
        brand=p.inquiry["brand"],
        service=p.inquiry["service"],
        offer=p.offer,
        accepted=p.accepted,
        brief=bool(p.brief),
        version=p.version,
        approved=p.approved,
        revision=p.revision,
        paid=bool(p.payment),
        frozen=p.frozen,
        ready=ready(p),
        checkout_enabled=configured(),
        test=os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_"),
    )


@app.post("/api/accept")
def accept(db=Depends(session, scope="function"), p=Depends(auth, scope="function")):
    check(not p.frozen)
    if not p.accepted:
        p.accepted = True
        p.state = "ORDER_CREATED"
        log(db, p, p.state, offer=p.offer["version"])
    return {"accepted": True}


class Brief(Input):
    product: str = Field(min_length=2, max_length=500)
    audience: str = Field(min_length=2, max_length=1000)
    assets: str = Field(min_length=3, max_length=1000)
    claims: str = Field(min_length=2, max_length=2000)
    approver: str = Field(min_length=2, max_length=200)
    rights: Literal[True]


@app.post("/api/brief")
def intake(
    data: Brief,
    db=Depends(session, scope="function"),
    p=Depends(auth, scope="function"),
):
    check(p.accepted and not p.frozen and not p.brief)
    p.brief = data.model_dump()
    log(db, p, "BRIEF_REVIEW")
    return {"received": True}


class Review(Input):
    approve: bool = Field(strict=True)
    version: int
    notes: str = Field(default="", max_length=2000)


@app.post("/api/review")
def review(
    data: Review,
    db=Depends(session, scope="function"),
    p=Depends(auth, scope="function"),
):
    check(
        not p.frozen
        and p.accepted
        and p.asset
        and p.version == data.version
        and not p.approved
        and not p.revision
    )
    if not data.approve:
        check(
            data.notes and p.version <= p.offer["revisions"],
            409,
            "Add feedback or contact support for a scope change.",
        )
        p.revision = True
    else:
        p.approved = True
    log(db, p, "APPROVED" if p.approved else "REVISION_REQUESTED", **data.model_dump())
    return {"ok": True}


def media(p, db, name):
    a = p.asset
    check(
        a
        and a["project"] == p.id
        and a["brand"] == p.inquiry["brand"]
        and not p.frozen,
        403,
    )
    path = DATA / a["id"] / (name + ".mp4")
    check(
        path.is_file() and hmac.compare_digest(filehash(path), a[name]),
        503,
        "File unavailable. Please contact support.",
    )
    log(db, p, name.upper() + "_GRANTED", version=p.version, sha256=a[name])
    return FileResponse(
        path,
        media_type="video/mp4",
        filename="approved-ad.mp4" if name == "master" else None,
    )


@app.get("/api/preview")
def preview(db=Depends(session, scope="function"), p=Depends(auth, scope="function")):
    return media(p, db, "preview")


@app.get("/api/master")
def download(db=Depends(session, scope="function"), p=Depends(auth, scope="function")):
    check(ready(p), 403)
    p.state = "DELIVERED"
    return media(p, db, "master")


def configured():
    return (
        os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_live_")
        or (
            os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_")
            and os.getenv("ALLOW_TEST_PAYMENTS") == "1"
        )
    ) and all(
        os.getenv("RAZORPAY_" + n)
        for n in ("ACCOUNT", "KEY_ID", "KEY_SECRET", "WEBHOOK_SECRET")
    )


def provider(method, route, body=None):
    try:
        response = httpx.request(
            method,
            "https://api.razorpay.com/v1/" + route,
            auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]),
            json=body,
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Payment service unavailable. Contact support before retrying."
        )


@app.post("/api/checkout")
def checkout(db=Depends(session, scope="function"), p=Depends(auth, scope="function")):
    check(p.accepted and not p.frozen and not p.payment)
    check(
        configured(),
        503,
        "Online payments are not enabled. Contact support for assistance.",
    )
    if not p.link:
        data = provider(
            "POST",
            "payment_links",
            dict(
                amount=p.offer["amount"],
                currency=p.offer["currency"],
                reference_id=p.id,
                description="Creative services " + p.id,
                accept_partial=False,
                notify={"sms": False, "email": False},
                reminder_enable=False,
            ),
        )
        target = urlparse(data["short_url"])
        check(
            target.scheme == "https"
            and target.hostname in ("rzp.io", "razorpay.com", "rzp.in"),
            502,
        )
        p.link = data["id"]
        p.checkout = data["short_url"]
        p.state = "PAYMENT_PENDING"
        log(db, p, p.state, link=p.link)
    return {"url": p.checkout}


def verify(p, pay):
    def matches(obj):
        return (
            obj.get("amount") == p.offer["amount"]
            and obj.get("currency") == p.offer["currency"]
        )

    check(matches(pay) and pay.get("status") == "captured" and pay.get("order_id"), 400)
    link = provider("GET", "payment_links/" + p.link)
    check(
        link.get("id") == p.link
        and link.get("reference_id") == p.id
        and link.get("status") == "paid"
        and matches(link)
        and link.get("amount_paid") == p.offer["amount"],
        400,
    )
    if link.get("order_id"):
        check(link["order_id"] == pay["order_id"], 400)
    linked = link.get("order_id") == pay["order_id"] or any(
        x.get("payment_id") == pay["id"] and x.get("status") == "captured"
        for x in link.get("payments") or []
    )
    check(linked, 400)
    captured = provider("GET", "payments/" + pay["id"])
    check(
        captured.get("id") == pay["id"]
        and captured.get("status") == "captured"
        and captured.get("captured") is True
        and captured.get("amount_refunded") == 0
        and captured.get("order_id") == pay["order_id"]
        and matches(captured),
        400,
    )


def process(db, body, eid):
    check(body["account_id"] == os.environ["RAZORPAY_ACCOUNT"], 403)
    if db.scalar(select(Event).filter_by(provider_event=eid)):
        return
    kind = body["event"]
    payload = body["payload"]
    if kind.startswith(("payment.dispute.", "refund.")):
        entity = payload["refund" if kind.startswith("refund.") else "dispute"][
            "entity"
        ]
        pid = entity["payment_id"]
        p = db.scalar(select(Project).filter_by(payment=pid).with_for_update())
        if p:
            p.frozen = True
            p.state = "ESCALATED"
        db.add(
            Event(
                project=p.id if p else None,
                kind=kind,
                blocked_payment=pid,
                detail={},
                provider_event=eid,
            )
        )
    elif kind == "payment_link.paid":
        link = payload["payment_link"]["entity"]["id"]
        p = db.scalar(select(Project).filter_by(link=link).with_for_update())
        check(p and p.accepted and link, 400)
        pay = payload["payment"]["entity"]
        pid = pay["id"]
        check(
            isinstance(pid, str) and pid.startswith("pay_") and pid[4:].isalnum(), 400
        )
        if p.payment:
            check(p.payment == pid, 400)
            return
        verify(p, pay)
        p.payment = pid
        p.provider_order = pay["order_id"]
        p.frozen = p.frozen or bool(
            db.scalar(select(Event).filter_by(blocked_payment=pid))
        )
        p.state = "ESCALATED" if p.frozen else "PAID_VERIFIED"
        db.add(
            Event(
                project=p.id, kind=p.state, detail={"payment": pid}, provider_event=eid
            )
        )


def commit_event(body, eid):
    # A refund can arrive before capture. Keep both updates in a stable order.
    with transaction() as db:
        lock_key(db, "payment-events")
        process(db, body, eid)


@app.post("/api/razorpay")
async def webhook(request: Request):
    check(configured(), 503)
    raw = await request.body()
    sig = hmac.digest(
        os.environ["RAZORPAY_WEBHOOK_SECRET"].encode(), raw, "sha256"
    ).hex()
    eid = request.headers.get("x-razorpay-event-id")
    check(
        eid
        and len(eid) <= 128
        and hmac.compare_digest(sig, request.headers.get("x-razorpay-signature", "")),
        403,
    )
    try:
        body = json.loads(raw)
        await run_in_threadpool(commit_event, body, eid)
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Malformed event")
    return {"received": True}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="site")
