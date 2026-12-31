"""Local-only HTTP exercise. Run on the host after building eventna-isolation-app.

Use a new internal Docker network, a PostgreSQL tmpfs and a disposable app.
No host port, production credentials, external traffic, service targets or acceptance flags.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ORIGIN = "http://127.0.0.1:4310"
VISITORS = 32
CLIENTS = 8


def docker(*args, env=None, source=None, check=True):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("DOCKER_")}
    return subprocess.run(["docker", "--host=unix:///var/run/docker.sock", *args],
                          env={**environment, **(env or {})}, input=source, text=True,
                          capture_output=True, check=check, timeout=180)


def local_rehearsal():
    compose = (Path(__file__).resolve().parents[1] / "compose.yaml").read_text()
    image = re.search(r"image: (postgres:18@sha256:[a-f0-9]{64})\s", compose).group(1)
    name = "eventna-http-" + secrets.token_hex(6)
    database = name + "-db"
    password = secrets.token_hex(32)
    docker("network", "create", "--internal", name)
    try:
        docker("run", "--pull=never", "-d", "--name", database, "--network", name,
               "--network-alias", "postgres", "--user", "postgres", "--security-opt=no-new-privileges",
               "--tmpfs", "/var/lib/postgresql:rw,uid=999,gid=999,mode=0700",
               "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=eventna_http_test", image,
               env={"POSTGRES_PASSWORD": password})
        for _ in range(45):
            if docker("exec", database, "pg_isready", "-h", "127.0.0.1", "-U", "postgres",
                      "-d", "eventna_http_test", check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("POSTGRES_STARTUP_FAILED")
        session = docker("run", "--pull=never", "-i", "--name", name, "--network", name,
                         "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                         "--tmpfs", "/tmp:rw,mode=1777", "--tmpfs", "/app/data:rw,uid=10001,gid=10001,mode=0700",
                         "-e", "PULSEX_ENV=test", "-e", "SEED_DEMO=false", "-e", "WEB_WORKERS=2",
                         "-e", "HOST=127.0.0.1", "-e", "PUBLIC_ORIGIN=" + ORIGIN,
                         "-e", "GUEST_ID_SECRET", "-e", "DATABASE_URL", "eventna-isolation-app", "python", "-",
                         env={"GUEST_ID_SECRET": secrets.token_hex(32),
                              "DATABASE_URL": f"postgresql+psycopg://postgres:{password}@postgres/eventna_http_test"},
                         source=Path(__file__).read_text() + "\ninside_container()\n", check=False)
        if session.returncode:
            # Only trusted labels leave the container. Never print a URL, token or traceback.
            codes = re.findall(r"^RuntimeError: ([A-Z0-9_]+)$", session.stderr, re.M)
            raise RuntimeError(codes[-1] if codes else "HTTP_REHEARSAL_FAILED")
        print(json.dumps(json.loads(session.stdout), indent=2))
    finally:
        docker("rm", "-fv", name, database, check=False)
        docker("network", "rm", name)


def prepare(engine):
    from sqlalchemy import inspect, insert
    from app.application import invitation_service as invitations
    from app.db import sites, versions
    from app.domain import default_config, normalize_config, now
    from tools.bootstrap_production import bootstrap
    from tools.migrate_postgres import apply_migrations

    if (os.getenv("PULSEX_ENV") != "test" or engine.url.database != "eventna_http_test"
            or engine.url.host != "postgres" or engine.url.query or inspect(engine).get_table_names()):
        raise RuntimeError("EMPTY_TEST_DATABASE_REQUIRED")
    applied = apply_migrations(engine)["applied"]
    bootstrap(engine, email="rehearsal@events.test", name="Rehearsal",
              credentials_path=Path("/app/data/http-bootstrap.json"))
    day = datetime.now(ZoneInfo("Asia/Aden")).date().isoformat()
    session = dict(kind="session", code="s1", title="جلسة تجريبية", room="أ",
                   start="2030-01-01T09:00:00+03:00", end="2030-01-01T10:00:00+03:00")
    cfg = normalize_config(dict(default_config("HTTP", "event"), records=[session], welcome=False))
    with engine.begin() as tx:
        tx.execute(insert(sites).values(id="http-event", slug="http-event", parent_id="platform",
                                        kind="event", draft=cfg, draft_rev=1, published_version=1))
        tx.execute(insert(versions).values(site_id="http-event", version=1, config=cfg, published_at=now()))
        invitations.save_policy(tx, "http-event", dict(enabled=True, visibility="public",
            registration_mode="auto", entry_mode="daily", days=[dict(date=day, capacity=VISITORS)]))
        tokens = [invitations.create_invitation(tx, "http-event",
                  dict(name="Synthetic", phone=f"+96777{i:07d}"))[1] for i in range(VISITORS)]
    return day, tokens, len(applied)


def measure(day, tokens):
    import httpx

    def journey(token):
        samples = {}
        path = "/api/public/invitations/" + token

        def request(label, url, **kwargs):
            start = time.perf_counter()
            response = client.request("POST" if kwargs else "GET", url, **kwargs)
            samples[label] = (time.perf_counter() - start) * 1000
            if response.status_code != 200 or "no-store" not in response.headers.get("cache-control", ""):
                raise RuntimeError(label + "_STATUS_" + str(response.status_code))
            return response

        try:
            calendar = request("CALENDAR", "/api/public/site/http-event/schedule.ics")
            if calendar.content.count(b"BEGIN:VEVENT") != 1:
                raise RuntimeError("CALENDAR_FORMAT")
            invite = request("INVITATION", path).json()["invitation"]
            if "phone" in invite or "token_hash" in invite:
                raise RuntimeError("PRIVATE_FIELD")
            result = request("RSVP", path + "/rsvp", json=dict(response="accepted", companions=0,
                             days=[day], consent=True, notice_version=1)).json()
            number = result["guest_number"]
            qr = f"/api/public/events/http-event/guests/{number}/qr"
            if result.get("qr_image_url") != qr or not re.fullmatch(r"G-[A-Za-z0-9-]+", number):
                raise RuntimeError("QR_SCOPE")
            if not request("QR", qr).content.startswith(b"\x89PNG"):
                raise RuntimeError("QR_FORMAT")
            return samples, number, None
        except (httpx.HTTPError, ValueError, KeyError, RuntimeError) as error:
            return samples, None, str(error) if isinstance(error, RuntimeError) else type(error).__name__

    with httpx.Client(base_url=ORIGIN, timeout=15, trust_env=False, headers={"Origin": ORIGIN}) as client:
        for _ in range(60):
            try:
                if client.get("/api/health/ready").json().get("status") == "ready":
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(.5)
        else:
            raise RuntimeError("APP_NOT_READY")
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=CLIENTS) as executor:
            results = list(executor.map(journey, tokens))
        seconds = time.perf_counter() - start
    failures = Counter(error for _, _, error in results if error)
    if failures:
        raise RuntimeError(failures.most_common(1)[0][0])
    if len({number for _, number, _ in results}) != VISITORS:
        raise RuntimeError("DUPLICATE_PASS")
    values = defaultdict(list)
    for sample, _, _ in results:
        for name, latency in sample.items():
            values[name].append(latency)
    return {"journeys": len(results), "clients": CLIENTS, "errors": 0, "elapsed_s": round(seconds, 3),
            "requests": sum(map(len, values.values())), "transport": "loopback HTTP",
            "p95_ms": {k: round(sorted(v)[math.ceil(.95 * len(v)) - 1], 2) for k, v in values.items()}}


def inside_container():
    from sqlalchemy import func, select
    from app.db import event_guests, make_engine

    if os.getuid() != 10001 or os.access("/app/app/server.py", os.W_OK):
        raise RuntimeError("IMAGE_PERMISSIONS")
    engine = make_engine()
    day, tokens, migrations = prepare(engine)
    server = subprocess.Popen([sys.executable, "run.py"], stdout=subprocess.DEVNULL)
    try:
        result = measure(day, tokens)
        with engine.connect() as tx:
            count = tx.scalar(select(func.count()).select_from(event_guests)
                              .where(event_guests.c.event_id == "http-event"))
            if count != VISITORS:
                raise RuntimeError("REGISTRATION_COUNT")
            version = tx.exec_driver_sql("SHOW server_version_num").scalar_one()
        print(json.dumps({**result, "postgres_version_num": version, "web_workers": 2,
                          "migrations": migrations, "registrations": count, "production_approval": False}))
    finally:
        server.terminate()
        server.wait(timeout=45)
        engine.dispose()


if __name__ == "__main__" and sys.argv[0] != "-":
    local_rehearsal()
