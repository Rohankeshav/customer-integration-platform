"""Run the M7 measurements and write docs/MEASUREMENTS.md.

Numbers come from this process only. Re-run after hardware or data changes:

    TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test \\
      uv run python scripts/measure.py
"""

from __future__ import annotations

import csv
import json
import os
import platform
import socket
import subprocess
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from alembic import command
from cip.api.app import create_app
from cip.db import QuarantineRecord, RawPayload, make_engine, make_session_factory
from cip.demo.source import create_demo_app
from cip.settings import Settings
from cip.synthetic.generate import generate_dataset
from cip.webhooks import sign_payload

ROOT = Path(__file__).resolve().parent.parent
ADMIN_KEY = "measure-admin"
SECRET_KEY = "9C_X2YOs0Ou-kr5K-Gb-ZumkPJ77uK1iIv9tPcuIH7A="
THROUGHPUT_ROWS = 5000


def _cpu_model() -> str:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return platform.processor() or "unknown"
    for line in text.splitlines():
        if line.lower().startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or "unknown"


def _mem_total() -> str:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                kib = int(line.split()[1])
                return f"{kib / (1024 * 1024):.2f} GiB MemTotal"
    except OSError:
        pass
    return "unknown"


def machine_spec() -> dict[str, str]:
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "cpu": _cpu_model(),
        "cpu_count": str(os.cpu_count() or "unknown"),
        "memory": _mem_total(),
        "python": platform.python_version(),
        "hostname": platform.node(),
    }


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url or url.startswith("sqlite"):
        raise SystemExit("Set TEST_DATABASE_URL to a disposable Postgres database")
    return url


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def reset_schema(url: str) -> None:
    config = alembic_config(url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def make_client(url: str) -> tuple[TestClient, object]:
    engine = make_engine(url)
    factory = make_session_factory(engine)
    app = create_app(
        settings=Settings(admin_key=ADMIN_KEY, secret_key=SECRET_KEY),
        session_factory=factory,
    )
    return TestClient(app), engine


def auth(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


def create_tenant(client: TestClient, slug: str, name: str) -> str:
    response = client.post(
        "/tenants",
        json={"slug": slug, "name": name},
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    if response.status_code != 201:
        raise RuntimeError(response.text)
    return response.json()["api_key"]


def start_demo(data_path: Path) -> tuple[str, uvicorn.Server, threading.Thread]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(create_demo_app(data_path), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return f"http://127.0.0.1:{port}", server, thread
        except OSError:
            time.sleep(0.05)
    server.should_exit = True
    raise RuntimeError("demo source did not start")


def records_per_minute(records: int, seconds: float) -> float:
    if seconds <= 0:
        raise RuntimeError("elapsed time was not positive")
    return records / seconds * 60.0


def measure_seed42_sync(url: str, data_dir: Path) -> dict:
    reset_schema(url)
    client, engine = make_client(url)
    globex_key = create_tenant(client, "globex", "Globex")
    headers = auth(globex_key)
    conn = client.post(
        "/tenants/globex/connections",
        json={"name": "csv", "connector_type": "csv", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    mapping = json.loads((ROOT / "mappings" / "globex.json").read_text())
    client.put(f"/connections/{connection_id}/mapping", json={"config": mapping}, headers=headers)

    files = []
    handles = []
    try:
        for name in ("customers.csv", "orders.csv", "transactions.csv"):
            handle = (data_dir / "globex" / name).open("rb")
            handles.append(handle)
            files.append(("files", (name, handle, "text/csv")))
        started = time.perf_counter()
        uploaded = client.post(
            f"/connections/{connection_id}/uploads", files=files, headers=headers
        )
        sync_seconds = time.perf_counter() - started
    finally:
        for handle in handles:
            handle.close()
    if uploaded.status_code != 200:
        raise RuntimeError(uploaded.text)
    fetched = uploaded.json()["records_fetched"]

    started = time.perf_counter()
    mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
    map_seconds = time.perf_counter() - started
    if mapped.status_code != 200:
        raise RuntimeError(mapped.text)

    engine.dispose()
    return {
        "tenant": "globex",
        "source": "seed-42 globex CSV (customers, orders, transactions)",
        "records_fetched": fetched,
        "sync_seconds": sync_seconds,
        "sync_records_per_minute": records_per_minute(fetched, sync_seconds),
        "map_accepted": mapped.json()["accepted"],
        "map_quarantined": mapped.json()["quarantined"],
        "map_seconds": map_seconds,
        "map_records_per_minute": records_per_minute(fetched, map_seconds),
        "sync_and_map_seconds": sync_seconds + map_seconds,
        "sync_and_map_records_per_minute": records_per_minute(
            fetched, sync_seconds + map_seconds
        ),
    }


def write_throughput_csv(path: Path, rows: int) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "cust_id",
                "email",
                "name",
                "mobile",
                "country",
                "status",
                "signup_date",
            ],
        )
        writer.writeheader()
        for i in range(rows):
            writer.writerow(
                {
                    "cust_id": f"T{i:05d}",
                    "email": f"user{i}@example.com",
                    "name": "Doe, Jane",
                    "mobile": "",
                    "country": "US",
                    "status": "active",
                    "signup_date": "25/12/2023",
                }
            )


def measure_throughput(url: str, tmp: Path) -> dict:
    reset_schema(url)
    client, engine = make_client(url)
    api_key = create_tenant(client, "bench", "Bench")
    headers = auth(api_key)
    conn = client.post(
        "/tenants/bench/connections",
        json={"name": "csv", "connector_type": "csv", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    mapping = json.loads((ROOT / "mappings" / "globex.json").read_text())
    client.put(f"/connections/{connection_id}/mapping", json={"config": mapping}, headers=headers)
    csv_path = tmp / "throughput_customers.csv"
    write_throughput_csv(csv_path, THROUGHPUT_ROWS)

    with csv_path.open("rb") as handle:
        started = time.perf_counter()
        uploaded = client.post(
            f"/connections/{connection_id}/uploads",
            files=[("files", ("customers.csv", handle, "text/csv"))],
            headers=headers,
        )
        sync_seconds = time.perf_counter() - started
    if uploaded.status_code != 200:
        raise RuntimeError(uploaded.text)
    fetched = uploaded.json()["records_fetched"]

    started = time.perf_counter()
    mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
    map_seconds = time.perf_counter() - started
    if mapped.status_code != 200:
        raise RuntimeError(mapped.text)
    engine.dispose()
    return {
        "source": f"{THROUGHPUT_ROWS} synthetic valid customer CSV rows (not the messy fixture)",
        "records_fetched": fetched,
        "sync_seconds": sync_seconds,
        "sync_records_per_minute": records_per_minute(fetched, sync_seconds),
        "map_accepted": mapped.json()["accepted"],
        "map_quarantined": mapped.json()["quarantined"],
        "map_seconds": map_seconds,
        "sync_and_map_seconds": sync_seconds + map_seconds,
        "sync_and_map_records_per_minute": records_per_minute(
            fetched, sync_seconds + map_seconds
        ),
    }


def _load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def known_injected_defects(data_dir: Path) -> list[dict]:
    """Rows the generator deliberately broke, identified from source fields."""
    found: list[dict] = []
    acme = json.loads((data_dir / "acme" / "crm_export.json").read_text(encoding="utf-8"))
    seen_ids: set[str] = set()
    for row in acme["customers"]:
        cust_id = row["customerId"]
        reasons = []
        if not str(row.get("emailAddress") or "").strip():
            reasons.append("blank emailAddress")
        if row.get("createdOn") == "13/40/2022":
            reasons.append("impossible createdOn")
        if cust_id in seen_ids:
            reasons.append("duplicate customerId")
        seen_ids.add(cust_id)
        if reasons:
            found.append(
                {
                    "tenant": "acme",
                    "entity_type": "customers",
                    "source_record_id": cust_id,
                    "injected": reasons,
                    "payload": row,
                }
            )

    for row in _load_csv(data_dir / "globex" / "customers.csv"):
        if row.get("email") == "not-an-email":
            found.append(
                {
                    "tenant": "globex",
                    "entity_type": "customers",
                    "source_record_id": row["cust_id"],
                    "injected": ["email not-an-email"],
                    "payload": row,
                }
            )

    orders = _load_csv(data_dir / "initech" / "orders.csv")
    seen_oids: set[str] = set()
    for row in orders:
        oid = row["oid"]
        if oid in seen_oids:
            found.append(
                {
                    "tenant": "initech",
                    "entity_type": "orders",
                    "source_record_id": oid,
                    "injected": ["duplicate oid"],
                    "payload": row,
                }
            )
        seen_oids.add(oid)

    for row in _load_csv(data_dir / "initech" / "customers.csv"):
        if not str(row.get("mail") or "").strip() or not str(row.get("nm") or "").strip():
            found.append(
                {
                    "tenant": "initech",
                    "entity_type": "customers",
                    "source_record_id": row["id"],
                    "injected": ["blank mail or name"],
                    "payload": row,
                }
            )
    return found


def measure_bad_records(url: str, data_dir: Path) -> dict:
    """Sync+map each synthetic tenant and compare quarantine to injected defects."""
    reset_schema(url)
    client, engine = make_client(url)
    factory = make_session_factory(engine)

    tenant_specs = [
        ("acme", "json"),
        ("globex", "csv"),
        ("initech", "csv"),
    ]
    per_tenant = []
    total_raw = 0
    total_quarantined = 0
    total_explained = 0

    demo_url, server, thread = start_demo(data_dir / "acme" / "crm_export.json")
    try:
        for slug, kind in tenant_specs:
            api_key = create_tenant(client, slug, slug)
            headers = auth(api_key)
            mapping = json.loads((ROOT / "mappings" / f"{slug}.json").read_text())
            if kind == "json":
                conn = client.post(
                    f"/tenants/{slug}/connections",
                    json={
                        "name": "src",
                        "connector_type": "rest",
                        "config": {
                            "base_url": demo_url,
                            "page_size": 50,
                            "resources": {
                                "customers": {"path": "/customers", "id_field": "customerId"},
                                "orders": {"path": "/orders", "id_field": "orderId"},
                                "transactions": {"path": "/transactions", "id_field": "txnId"},
                            },
                        },
                    },
                    headers=headers,
                )
                connection_id = conn.json()["id"]
                client.put(
                    f"/connections/{connection_id}/mapping",
                    json={"config": mapping},
                    headers=headers,
                )
                synced = client.post(f"/connections/{connection_id}/sync", headers=headers)
            else:
                conn = client.post(
                    f"/tenants/{slug}/connections",
                    json={"name": "src", "connector_type": "csv", "config": {}},
                    headers=headers,
                )
                connection_id = conn.json()["id"]
                client.put(
                    f"/connections/{connection_id}/mapping",
                    json={"config": mapping},
                    headers=headers,
                )
                handles = []
                files = []
                try:
                    for name in ("customers.csv", "orders.csv", "transactions.csv"):
                        handle = (data_dir / slug / name).open("rb")
                        handles.append(handle)
                        files.append(("files", (name, handle, "text/csv")))
                    synced = client.post(
                        f"/connections/{connection_id}/uploads",
                        files=files,
                        headers=headers,
                    )
                finally:
                    for handle in handles:
                        handle.close()
            if synced.status_code != 200:
                raise RuntimeError(synced.text)
            mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
            if mapped.status_code != 200:
                raise RuntimeError(mapped.text)

            with factory() as session:
                raw_count = session.scalar(
                    select(func.count())
                    .select_from(RawPayload)
                    .where(RawPayload.connection_id == connection_id)
                )
                quarantines = list(
                    session.scalars(
                        select(QuarantineRecord).where(
                            QuarantineRecord.connection_id == connection_id
                        )
                    )
                )
                raw_by_id = {
                    row.id: row
                    for row in session.scalars(
                        select(RawPayload).where(RawPayload.connection_id == connection_id)
                    )
                }
            explained = sum(1 for row in quarantines if (row.reason or "").strip())
            quarantined_payloads = [
                {
                    "entity_type": raw_by_id[row.raw_payload_id].entity_type,
                    "payload": raw_by_id[row.raw_payload_id].payload,
                    "reason": row.reason,
                }
                for row in quarantines
            ]
            per_tenant.append(
                {
                    "tenant": slug,
                    "raw_records": raw_count,
                    "accepted": mapped.json()["accepted"],
                    "quarantined": mapped.json()["quarantined"],
                    "quarantine_with_reason": explained,
                    "quarantined_payloads": quarantined_payloads,
                }
            )
            total_raw += int(raw_count or 0)
            total_quarantined += mapped.json()["quarantined"]
            total_explained += explained
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        engine.dispose()

    defects = known_injected_defects(data_dir)
    caught = []
    missed = []
    quarantined_lookup = {
        tenant["tenant"]: tenant["quarantined_payloads"] for tenant in per_tenant
    }
    for defect in defects:
        # CSV uploads store source_record_id from an "id" column, which these
        # fixtures do not all use. Match the quarantined raw payload instead.
        hit = any(
            item["entity_type"] == defect["entity_type"]
            and item["payload"] == defect["payload"]
            for item in quarantined_lookup.get(defect["tenant"], [])
        )
        entry = {
            "tenant": defect["tenant"],
            "entity_type": defect["entity_type"],
            "source_record_id": defect["source_record_id"],
            "injected": defect["injected"],
        }
        if hit:
            caught.append(entry)
        else:
            missed.append(entry)

    share_quarantined = (total_quarantined / total_raw) if total_raw else 0.0
    share_explained = (total_explained / total_quarantined) if total_quarantined else 0.0
    share_injected_caught = (len(caught) / len(defects)) if defects else 0.0
    return {
        "raw_records": total_raw,
        "quarantined": total_quarantined,
        "quarantine_with_reason": total_explained,
        "share_quarantined": share_quarantined,
        "share_quarantine_explained": share_explained,
        "injected_defects": len(defects),
        "injected_caught": len(caught),
        "injected_missed": missed,
        "share_injected_caught": share_injected_caught,
        "per_tenant": [
            {k: v for k, v in tenant.items() if k != "quarantined_payloads"}
            for tenant in per_tenant
        ],
        "caught": caught,
    }


def measure_onboarding(url: str, data_dir: Path) -> dict:
    reset_schema(url)
    client, engine = make_client(url)
    demo_url, server, thread = start_demo(data_dir / "acme" / "crm_export.json")
    steps = [
        "POST /tenants (admin key)",
        "POST /tenants/{slug}/connections (REST to demo source)",
        "PUT /connections/{id}/mapping",
        "POST /connections/{id}/sync",
        "POST /connections/{id}/map",
        "GET /connections/{id}/quarantine",
    ]
    mapping = json.loads((ROOT / "mappings" / "acme.json").read_text())
    try:
        started = time.perf_counter()
        created = client.post(
            "/tenants",
            json={"slug": "onboard", "name": "Onboard"},
            headers={"X-Admin-Key": ADMIN_KEY},
        )
        if created.status_code != 201:
            raise RuntimeError(created.text)
        api_key = created.json()["api_key"]
        headers = auth(api_key)
        conn = client.post(
            "/tenants/onboard/connections",
            json={
                "name": "crm rest",
                "connector_type": "rest",
                "config": {
                    "base_url": demo_url,
                    "page_size": 20,
                    "resources": {
                        "customers": {"path": "/customers", "id_field": "customerId"},
                        "orders": {"path": "/orders", "id_field": "orderId"},
                        "transactions": {"path": "/transactions", "id_field": "txnId"},
                    },
                },
            },
            headers=headers,
        )
        if conn.status_code != 201:
            raise RuntimeError(conn.text)
        connection_id = conn.json()["id"]
        put = client.put(
            f"/connections/{connection_id}/mapping",
            json={"config": mapping},
            headers=headers,
        )
        if put.status_code != 200:
            raise RuntimeError(put.text)
        synced = client.post(f"/connections/{connection_id}/sync", headers=headers)
        if synced.status_code != 200:
            raise RuntimeError(synced.text)
        mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
        if mapped.status_code != 200:
            raise RuntimeError(mapped.text)
        quarantine = client.get(f"/connections/{connection_id}/quarantine", headers=headers)
        if quarantine.status_code != 200:
            raise RuntimeError(quarantine.text)
        elapsed = time.perf_counter() - started
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        engine.dispose()
    return {
        "method": (
            "scripted FastAPI TestClient calls; the REST sync fetched the demo "
            "source over local HTTP"
        ),
        "steps": steps,
        "step_count": len(steps),
        "seconds": elapsed,
        "records_fetched": synced.json()["records_fetched"],
        "accepted": mapped.json()["accepted"],
        "quarantined": mapped.json()["quarantined"],
        "note": (
            "Wall-clock time for the scripted API path on this machine. "
            "It is not a measurement of a human operator using the admin UI."
        ),
    }


def measure_webhook_duplicates(url: str) -> dict:
    reset_schema(url)
    client, engine = make_client(url)
    api_key = create_tenant(client, "hooks", "Hooks")
    headers = auth(api_key)
    conn = client.post(
        "/tenants/hooks/connections",
        json={"name": "hooks", "connector_type": "webhook", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    secret = "whsec_measure"
    client.put(
        f"/connections/{connection_id}/secrets",
        json={"secrets": {"webhook_secret": secret}},
        headers=headers,
    )
    body = json.dumps(
        {
            "event_id": "evt-measure-1",
            "entity_type": "customers",
            "record": {"id": "C-measure", "email": "measure@example.com"},
        }
    ).encode()
    timestamp = str(int(time.time()))
    hook_headers = {
        "X-CIP-Timestamp": timestamp,
        "X-CIP-Signature": sign_payload(secret, timestamp, body),
        "Content-Type": "application/json",
    }
    deliveries = 5
    statuses = []
    started = time.perf_counter()
    for _ in range(deliveries):
        response = client.post(
            f"/webhooks/{connection_id}", content=body, headers=hook_headers
        )
        statuses.append(response.json())
    elapsed = time.perf_counter() - started
    payloads = client.get(f"/connections/{connection_id}/raw-payloads", headers=headers)
    engine.dispose()
    accepted = sum(1 for item in statuses if item.get("status") == "accepted")
    duplicates = sum(1 for item in statuses if item.get("status") == "duplicate")
    return {
        "deliveries": deliveries,
        "accepted": accepted,
        "duplicate_responses": duplicates,
        "raw_payloads_stored": len(payloads.json()),
        "seconds": elapsed,
        "statuses": [item.get("status") for item in statuses],
    }


def fmt_seconds(value: float) -> str:
    return f"{value:.6f}"


def fmt_rate(value: float) -> str:
    # Six decimals keeps the printed rate from rounding up past the measured value's scale.
    return f"{value:.6f}"


def fmt_share(value: float) -> str:
    return f"{value:.6f}"


def render_markdown(report: dict) -> str:
    spec = report["machine"]
    seed = report["seed42"]
    thru = report["throughput"]
    bad = report["bad_records"]
    onboard = report["onboarding"]
    hooks = report["webhooks"]
    missed = bad["injected_missed"]
    missed_text = "none" if not missed else json.dumps(missed, indent=2)
    lines = [
        "# Measurements (M7)",
        "",
        "These numbers were produced by `uv run python scripts/measure.py`.",
        "They describe this machine and these synthetic inputs. They are not",
        "production SLAs and they do not describe real customers.",
        "",
        f"Recorded at: {report['recorded_at']} (UTC)",
        "",
        "## Machine",
        "",
        f"- OS: {spec['os']}",
        f"- CPU: {spec['cpu']} ({spec['cpu_count']} logical CPUs)",
        f"- Memory: {spec['memory']}",
        f"- Python: {spec['python']}",
        f"- Database: {report['database']}",
        "",
        "## Records synced per minute",
        "",
        "Rate = records / elapsed seconds * 60. Elapsed time is wall clock from",
        "the TestClient call start to response, including API and Postgres work.",
        "",
        "### Seed-42 Globex CSV",
        "",
        f"- Source: {seed['source']}",
        f"- Records fetched: {seed['records_fetched']}",
        f"- Sync wall time: {fmt_seconds(seed['sync_seconds'])} s",
        f"- Sync rate: {fmt_rate(seed['sync_records_per_minute'])} records/min",
        f"- Map accepted / quarantined: {seed['map_accepted']} / {seed['map_quarantined']}",
        f"- Map wall time: {fmt_seconds(seed['map_seconds'])} s",
        f"- Map rate: {fmt_rate(seed['map_records_per_minute'])} records/min",
        f"- Sync+map wall time: {fmt_seconds(seed['sync_and_map_seconds'])} s",
        f"- Sync+map rate: {fmt_rate(seed['sync_and_map_records_per_minute'])} records/min",
        "",
        "### Larger valid CSV (throughput)",
        "",
        f"- Source: {thru['source']}",
        f"- Records fetched: {thru['records_fetched']}",
        f"- Sync wall time: {fmt_seconds(thru['sync_seconds'])} s",
        f"- Sync rate: {fmt_rate(thru['sync_records_per_minute'])} records/min",
        f"- Map accepted / quarantined: {thru['map_accepted']} / {thru['map_quarantined']}",
        f"- Map wall time: {fmt_seconds(thru['map_seconds'])} s",
        f"- Sync+map wall time: {fmt_seconds(thru['sync_and_map_seconds'])} s",
        f"- Sync+map rate: {fmt_rate(thru['sync_and_map_records_per_minute'])} records/min",
        "",
        "## Bad records caught and explained",
        "",
        "A quarantined row counts as explained when `reason` is non-empty.",
        "Injected defects are the rows the generator deliberately broke",
        "(blank or invalid email, impossible date, duplicate id, blank name).",
        "",
        f"- Raw records mapped: {bad['raw_records']}",
        f"- Quarantined: {bad['quarantined']}",
        f"- Quarantine share of raw records: {fmt_share(bad['share_quarantined'])}",
        f"- Quarantine rows with a reason: {bad['quarantine_with_reason']}",
        "- Share of quarantines that have a reason: "
        f"{fmt_share(bad['share_quarantine_explained'])}",
        f"- Injected defects identified in source files: {bad['injected_defects']}",
        f"- Injected defects that landed in quarantine: {bad['injected_caught']}",
        f"- Share of injected defects caught: {fmt_share(bad['share_injected_caught'])}",
        f"- Injected defects not quarantined: {missed_text}",
        "",
        "Per tenant:",
        "",
    ]
    for tenant in bad["per_tenant"]:
        lines.append(
            f"- {tenant['tenant']}: raw {tenant['raw_records']}, "
            f"accepted {tenant['accepted']}, quarantined {tenant['quarantined']}, "
            f"with reason {tenant['quarantine_with_reason']}"
        )
    lines.extend(
        [
            "",
            "## Time and steps to onboard a new customer source",
            "",
            f"- Method: {onboard['method']}",
            f"- Steps: {onboard['step_count']}",
        ]
    )
    for index, step in enumerate(onboard["steps"], start=1):
        lines.append(f"  {index}. {step}")
    lines.extend(
        [
            f"- Wall time: {fmt_seconds(onboard['seconds'])} s",
            f"- Records fetched: {onboard['records_fetched']}",
            f"- Accepted / quarantined: {onboard['accepted']} / {onboard['quarantined']}",
            f"- Note: {onboard['note']}",
            "",
            "## Webhook duplicate handling",
            "",
            f"- Identical signed deliveries of one event_id: {hooks['deliveries']}",
            f"- Accepted: {hooks['accepted']}",
            f"- Duplicate responses: {hooks['duplicate_responses']}",
            f"- Raw payloads stored: {hooks['raw_payloads_stored']}",
            f"- Status sequence: {', '.join(hooks['statuses'])}",
            f"- Wall time for the {hooks['deliveries']} deliveries: "
            f"{fmt_seconds(hooks['seconds'])} s",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    url = database_url()
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp) / "synthetic"
        generate_dataset(data_dir, seed=42)
        report = {
            "recorded_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "machine": machine_spec(),
            "database": "PostgreSQL via TEST_DATABASE_URL (disposable database)",
            "git_head": subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "seed42": measure_seed42_sync(url, data_dir),
            "throughput": measure_throughput(url, Path(tmp)),
            "bad_records": measure_bad_records(url, data_dir),
            "onboarding": measure_onboarding(url, data_dir),
            "webhooks": measure_webhook_duplicates(url),
        }
    out_json = ROOT / "docs" / "measurements.json"
    out_md = ROOT / "docs" / "MEASUREMENTS.md"
    # Drop bulky caught list from the committed JSON; the markdown has the counts.
    serializable = json.loads(json.dumps(report, default=str))
    serializable["bad_records"].pop("caught", None)
    out_json.write_text(json.dumps(serializable, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_markdown(report), encoding="utf-8")
    print(out_md.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
