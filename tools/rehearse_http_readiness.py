"""Local-only HTTP exercise. Run on the host after building eventna-isolation-app.

Use a new internal Docker network, a PostgreSQL tmpfs and a disposable app.
With --https also exercise the pinned Caddy proxy and race for the final seat.
No host port, production credentials, external traffic, service targets or acceptance flags.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
from threading import Barrier
import time
from zoneinfo import ZoneInfo

ORIGIN = "http://127.0.0.1:4310"
TLS_ORIGIN = "https://field.test:8443"
VISITORS = 32
CLIENTS = 8


def docker(*args, env=None, source=None, check=True):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("DOCKER_")}
    return subprocess.run(["docker", "--host=unix:///var/run/docker.sock", *args],
                          env={**environment, **(env or {})}, input=source, text=True,
                          capture_output=True, check=check, timeout=180)


def start_proxy(compose, network):
    """Temporary CA owned by this run. Trust its public certificate only in the test client."""
    image = re.search(r"image: (caddy:2@sha256:[a-f0-9]{64})\s", compose).group(1)
    # The upstream binary carries cap_net_bind_service. Drop the file capability
    # in the QA image so the high-port listener needs no container capabilities.
    recipe = f"FROM {image}\nRUN cp /usr/bin/caddy /usr/local/bin/field-proxy\nUSER 10001:10001\n"
    image = docker("build", "--network=none", "--quiet", "-", source=recipe).stdout.strip()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise RuntimeError("LOCAL_PROXY_BUILD_FAILED")
    name = network + "-proxy"
    docker("run", "--pull=never", "-d", "--name", name, "--network", network,
           # Keep requests for the isolated service on the internal network.
           "--network-alias", "field.test", "-e", "NO_PROXY=app", "-e", "no_proxy=app",
           "--user", "10001:10001", "--read-only", "--cap-drop=ALL",
           "--security-opt=no-new-privileges", "--tmpfs", "/tmp:rw,mode=1777",
           "--tmpfs", "/config:rw,uid=10001,gid=10001,mode=0700",
           "--tmpfs", "/data:rw,uid=10001,gid=10001,mode=0700", image,
           "field-proxy", "reverse-proxy", "--from", TLS_ORIGIN, "--to", "http://app:4310",
           "--internal-certs", "--disable-redirects")
    for _ in range(15):
        ca = docker("exec", name, "cat", "/data/caddy/pki/authorities/local/root.crt", check=False)
        if ca.returncode == 0 and ca.stdout.startswith("-----BEGIN CERTIFICATE-----"):
            return ca.stdout
        time.sleep(.3)
    raise RuntimeError("LOCAL_PROXY_STARTUP_FAILED")


def local_rehearsal(https=False):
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
        origin = TLS_ORIGIN if https else ORIGIN
        host = "0.0.0.0" if https else "127.0.0.1"
        ca = start_proxy(compose, name) if https else ""
        session = docker("run", "--pull=never", "-i", "--name", name, "--network", name,
                         "--network-alias", "app", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                         "--tmpfs", "/tmp:rw,mode=1777", "--tmpfs", "/app/data:rw,uid=10001,gid=10001,mode=0700",
                         "-e", "PULSEX_ENV=test", "-e", "SEED_DEMO=false", "-e", "WEB_WORKERS=2",
                         "-e", "HOST=" + host, "-e", "PUBLIC_ORIGIN=" + origin, "-e", "EVENTNA_TEST_CA",
                         "-e", "GUEST_ID_SECRET", "-e", "DATABASE_URL", "eventna-isolation-app", "python", "-",
                         env={"GUEST_ID_SECRET": secrets.token_hex(32), "EVENTNA_TEST_CA": ca,
                              "DATABASE_URL": f"postgresql+psycopg://postgres:{password}@postgres/eventna_http_test"},
                         source=Path(__file__).read_text() + "\ninside_container()\n", check=False)
        if session.returncode:
            # Only trusted labels leave the container. Never print a URL, token or traceback.
            codes = re.findall(r"^RuntimeError: ([A-Z0-9_]+)$", session.stderr, re.M)
            raise RuntimeError(codes[-1] if codes else "HTTP_REHEARSAL_FAILED")
        print(json.dumps(json.loads(session.stdout), indent=2))
    finally:
        if https:
            docker("rm", "-fv", name + "-proxy", check=False)
        docker("rm", "-fv", name, database, check=False)
        docker("network", "rm", name)


def prepare(engine, https=False):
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
            registration_mode="auto", entry_mode="daily", days=[dict(date=day, capacity=VISITORS + int(https))]))
        tokens = [invitations.create_invitation(tx, "http-event",
                  dict(name="Synthetic", phone=f"+96777{i:07d}"))[1] for i in range(VISITORS + (2 if https else 0))]
    return day, tokens, len(applied)


def last_seat(client, day, tokens):
    barrier = Barrier(2, timeout=10)
    body = dict(response="accepted", companions=0, days=[day], consent=True, notice_version=1)

    def accept(token):
        barrier.wait()
        return client.post("/api/public/invitations/" + token + "/rsvp", json=body)

    path = "/api/public/invitations/" + tokens[0] + "/rsvp"
    if client.post(path, json=body, headers={"Origin": "https://other.test"}).status_code != 403:
        raise RuntimeError("CROSS_ORIGIN_ACCEPTED")
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(accept, tokens))
    if sorted(r.status_code for r in responses) != [200, 409]:
        raise RuntimeError("LAST_SEAT_CONFLICT")
    winner = next(r for r in responses if r.status_code == 200)
    loser = next(r for r in responses if r.status_code == 409)
    if loser.json().get("detail") != "DAY_CAPACITY_FULL" or not winner.json().get("guest_number"):
        raise RuntimeError("LAST_SEAT_RESULT")
    return {"approved": 1, "full": 1, "foreign_origin_rejected": True}


def measure(day, tokens, ca=""):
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
            if ca and ("max-age=" not in response.headers.get("strict-transport-security", "") or
                       response.headers.get("referrer-policy") != "no-referrer" or
                       "noindex" not in response.headers.get("x-robots-tag", "")):
                raise RuntimeError(label + "_PRIVACY_HEADERS")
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

    origin = TLS_ORIGIN if ca else ORIGIN
    trust = ssl.create_default_context(cadata=ca) if ca else True
    startup_error = "NOT_READY"
    with httpx.Client(base_url=origin, timeout=15, trust_env=False, verify=trust, headers={"Origin": origin}) as client:
        for _ in range(60):
            try:
                response = client.get("/api/health/ready")
                startup_error = "STATUS_" + str(response.status_code)
                if response.status_code == 200 and response.json().get("status") == "ready":
                    break
            except (httpx.HTTPError, ValueError) as exc:
                startup_error = type(exc).__name__.upper()
            time.sleep(.5)
        else:
            raise RuntimeError("APP_NOT_READY_" + startup_error)
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=CLIENTS) as executor:
            results = list(executor.map(journey, tokens[:VISITORS]))
        seconds = time.perf_counter() - start
        failures = Counter(error for _, _, error in results if error)
        if failures:
            raise RuntimeError(failures.most_common(1)[0][0])
        extra = {"last_seat": last_seat(client, day, tokens[VISITORS:])} if ca else {}
    if len({number for _, number, _ in results}) != VISITORS:
        raise RuntimeError("DUPLICATE_PASS")
    values = defaultdict(list)
    for sample, _, _ in results:
        for name, latency in sample.items():
            values[name].append(latency)
    return {"journeys": len(results), "clients": CLIENTS, "errors": 0, "elapsed_s": round(seconds, 3),
            "requests": sum(map(len, values.values())), "transport": "HTTPS via Caddy" if ca else "loopback HTTP", **extra,
            "p95_ms": {k: round(sorted(v)[math.ceil(.95 * len(v)) - 1], 2) for k, v in values.items()}}


def inside_container():
    from sqlalchemy import func, select
    from app.db import event_guests, make_engine

    if os.getuid() != 10001 or os.access("/app/app/server.py", os.W_OK):
        raise RuntimeError("IMAGE_PERMISSIONS")
    engine = make_engine()
    ca = os.environ.pop("EVENTNA_TEST_CA", "")
    day, tokens, migrations = prepare(engine, bool(ca))
    server = subprocess.Popen([sys.executable, "run.py"], stdout=subprocess.DEVNULL)
    try:
        result = measure(day, tokens, ca)
        with engine.connect() as tx:
            count = tx.scalar(select(func.count()).select_from(event_guests)
                              .where(event_guests.c.event_id == "http-event"))
            if count != VISITORS + int(bool(ca)):
                raise RuntimeError("REGISTRATION_COUNT")
            version = tx.exec_driver_sql("SHOW server_version_num").scalar_one()
        print(json.dumps({**result, "postgres_version_num": version, "web_workers": 2,
                          "migrations": migrations, "registrations": count, "production_approval": False}))
    finally:
        server.terminate()
        server.wait(timeout=45)
        engine.dispose()


if __name__ == "__main__" and sys.argv[0] != "-":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--https", action="store_true", help="Use the local temporary CA and check the last seat")
    local_rehearsal(https=parser.parse_args().https)
