"""Explicit synthetic HTTP concurrency checks on disposable PostgreSQL schemas."""

import json
import os
from pathlib import Path
import pytest
from test_proration_trials import prepare, COMMAND, UNDO
from sqlalchemy import select
from app.infrastructure.persistence.tables import audit
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from tests.test_tenant_support import app, actors, space, join
from test_tenant_billing import system, sandbox_case
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from sqlalchemy import insert

pytestmark = pytest.mark.skipif(
    not all(
        os.getenv(k, "").startswith("postgresql+psycopg://")
        for k in ["PX_BILLING_TEST_DATABASE_URL", "PX_SUPPORT_TEST_DATABASE_URL"]
    ),
    reason="Two isolated native PostgreSQL fixture URLs required",
)


def save(name, data):
    if os.getenv("PX_QA_OUTPUT"):
        root = Path(os.environ["PX_QA_OUTPUT"])
        root.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def race(n, fn):
    barrier = Barrier(n, timeout=30)

    def run(i):
        barrier.wait()
        return fn(i)

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(run, range(n)))


def test_archive_during_send(actors, app):
    assert app.state.engine.dialect.name == "postgresql"
    _, (owner, oid), (member, mid), _ = actors
    base = space(owner)
    join(owner, member, base)
    with app.state.engine.begin() as tx:
        tx.execute(
            insert(resource_ownerships).values(
                tenant_id=base.rsplit("/", 1)[1], kind="event", resource_id="event-demo"
            )
        )
    rooms = base + "/chat/rooms"
    path = (
        rooms
        + "/"
        + owner.post(
            rooms,
            json=dict(
                event_id="event-demo",
                participant_ids=[mid, oid],
                name="Archive test",
                request_key=uuid4().hex,
            ),
        ).json()["id"]
    )
    count = 0
    rows = []
    for k in range(6):
        body = dict(archived=True, revision=2 * k)

        def send(i):
            if i == k:
                return owner.put(path + "/archive", json=body)
            return member.post(
                path + "/messages", json=dict(body="sample", request_key=uuid4().hex)
            )

        results = race(7, send)
        assert results.pop(k).is_success
        assert all(
            r.is_success
            or (r.status_code == 409 and r.json()["detail"] == "CHAT_EVENT_ARCHIVED")
            for r in results
        )
        count += sum(r.is_success for r in results)
        denied = race(
            4,
            lambda _: member.post(
                path + "/messages", json=dict(body="archived", request_key=uuid4().hex)
            ),
        )
        assert all(r.status_code == 409 for r in denied)
        app.state.engine.dispose()
        data = owner.get(path).json()
        assert data["room"]["archived"] and data["room"]["sequence"] == count
        assert all(m["body"] == "sample" for m in data["messages"])
        assert len(data["messages"]) == count
        assert owner.put(
            path + "/archive", json=dict(archived=False, revision=2 * k + 1)
        ).is_success
        assert owner.put(path + "/archive", json=body).status_code == 409
        rows.append(
            dict(
                round=k + 1,
                sent=sum(r.is_success for r in results),
                denied=sum(r.status_code == 409 for r in results),
                blocked_after=4,
                total=count,
            )
        )
    save("archive_race.json", rows)


def test_reconciliation_during_review(system):
    app, admin, owner, other = system
    assert app.state.engine.dialect.name == "postgresql"
    base, url, command = sandbox_case(system)
    invoice = command["invoice_id"]
    settle = (
        base.replace("/account/", "/admin/") + "/invoices/" + invoice + "/reconcile"
    )
    payment = dict(
        request_key="test-payment",
        reference="ref-test",
        currency="KWD",
        amount_minor=1050,
    )
    prior = owner.post(url, json=dict(command, scenario="split_refund")).json()["item"]
    assert prior["net_minor"] == 0

    def perform(i):
        if i % 3 == 0:
            return admin.post(settle, json=payment)
        return owner.post(
            url,
            json=dict(command, scenario="split_refund", request_key="test-" + str(i)),
        )

    results = race(12, perform)
    receipts = [r.json() for i, r in enumerate(results) if i % 3 == 0]
    assert all(results[i].is_success for i in [0, 3, 6, 9])
    assert all(r == receipts[0] for r in receipts)
    assert all(r.is_success or r.status_code == 409 for r in results)
    app.state.engine.dispose()
    report = owner.get(url).json()
    assert report["invoice_states"] == {invoice: "settled"}
    assert report["items"][-1] == prior
    assert len(report["items"]) == 1 + sum(
        r.is_success for i, r in enumerate(results) if i % 3
    )
    final = owner.get(base).json()
    assert len(final["invoices"]) == 1 and final["invoices"][0]["status"] == "settled"
    assert final["subscription"]["status"] == "active"
    assert other.get(url).status_code == 404
    save(
        "reconcile_race.json",
        dict(
            settlement_requests=4,
            invoices=1,
            trials_before_settlement=len(report["items"]) - 1,
            stale_denied=sum(r.status_code == 409 for r in results),
        ),
    )


def test_distinct_and_identical_requests_across_connections(system):
    app, _, owner, other = system
    assert app.state.engine.dialect.name == "postgresql"
    base, _, _, _, quote = prepare(system, 350)
    url = base + "/proration-trials"
    before = owner.get(base).json()
    report = []
    for i in range(8):
        preview = "price" if i == 0 else "quote-" + str(i)
        if i:
            quote(preview)
        for action in ("simulate", "reverse"):
            barrier = Barrier(8, timeout=30)

            def request(n):
                barrier.wait()
                body = dict(
                    COMMAND if action == "simulate" else UNDO,
                    preview_key=preview,
                    request_key=action + "-" + str(i) + "-" + str(n if i % 2 else 0),
                )
                if action == "reverse":
                    body["original_revision"] = i * 2 + 1
                return owner.post(url, json=body)

            with ThreadPoolExecutor(8) as pool:
                results = list(pool.map(request, range(8)))
            fresh = [
                r for r in results if r.is_success and r.json()["replayed"] == False
            ]
            replays = [
                r for r in results if r.is_success and r.json()["replayed"] == True
            ]
            conflicts = [
                r
                for r in results
                if r.status_code == 409
                and r.json()["detail"] == "PRORATION_TRIAL_ALREADY_RECORDED"
            ]
            assert [len(fresh), len(replays), len(conflicts)] == (
                [1, 0, 7] if i % 2 else [1, 7, 0]
            )
            item = fresh[0].json()["item"]
            assert item["resulting_minor"] == (-250 if action == "simulate" else 0)
            assert all(r.json()["item"] == item for r in replays)
            report.append(
                dict(
                    action=action,
                    case=i + 1,
                    requests=8,
                    new=1,
                    replays=len(replays),
                    conflicts=len(conflicts),
                    net=item["resulting_minor"],
                )
            )
            app.state.engine.dispose()
    page = owner.get(url).json()
    rows = (
        page["items"]
        + owner.get(url, params={"before": page["next_before"]}).json()["items"]
    )
    assert len(rows) == 16 and sum(r["delta_minor"] for r in rows) == 0
    assert all(
        r["reversed_by"] == r["revision"] + 1
        for r in rows
        if r["inputs"]["action"] == "simulate"
    )
    assert owner.get(base).json() == before
    assert other.get(url).status_code == 404
    with app.state.engine.begin() as tx:
        actions = (
            tx.execute(
                select(audit.c.action).where(
                    audit.c.action.in_(
                        [
                            "tenant_proration_trial_saved",
                            "tenant_proration_trial_reversed",
                        ]
                    )
                )
            )
            .scalars()
            .all()
        )
        assert (
            actions.count("tenant_proration_trial_saved")
            == actions.count("tenant_proration_trial_reversed")
            == 8
        )
    save("races.json", report)
