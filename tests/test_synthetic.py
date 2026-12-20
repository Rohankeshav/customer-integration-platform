"""Synthetic generator is deterministic and writes the expected shapes."""

import csv
import json
from pathlib import Path

from cip.synthetic import GENERATOR_SEED, generate_dataset
from cip.synthetic.generate import main


def test_generator_is_deterministic(tmp_path: Path):
    first = generate_dataset(tmp_path / "a", seed=GENERATOR_SEED)
    second = generate_dataset(tmp_path / "b", seed=GENERATOR_SEED)
    # Paths differ by out_dir; seed and per-tenant counts must match.
    assert first["seed"] == second["seed"] == GENERATOR_SEED
    assert [t["counts"] for t in first["tenants"]] == [t["counts"] for t in second["tenants"]]
    assert (tmp_path / "a" / "acme" / "crm_export.json").read_text() == (
        tmp_path / "b" / "acme" / "crm_export.json"
    ).read_text()
    assert (tmp_path / "a" / "globex" / "customers.csv").read_text() == (
        tmp_path / "b" / "globex" / "customers.csv"
    ).read_text()


def test_generator_writes_expected_layouts(tmp_path: Path):
    manifest = generate_dataset(tmp_path, seed=GENERATOR_SEED)
    assert manifest["seed"] == GENERATOR_SEED
    assert {t["slug"] for t in manifest["tenants"]} == {"acme", "globex", "initech"}

    acme = json.loads((tmp_path / "acme" / "crm_export.json").read_text())
    assert set(acme) == {"customers", "orders", "transactions"}
    assert acme["customers"][0]["customerId"].startswith("ACM-")
    # Deliberate duplicate customer row for later idempotency / quarantine demos.
    ids = [row["customerId"] for row in acme["customers"]]
    assert len(ids) > len(set(ids))

    with (tmp_path / "globex" / "customers.csv").open(newline="") as handle:
        globex_rows = list(csv.DictReader(handle))
    assert "cust_id" in globex_rows[0]
    assert "email" in globex_rows[0]

    with (tmp_path / "initech" / "orders.csv").open(newline="") as handle:
        initech_orders = list(csv.DictReader(handle))
    oids = [row["oid"] for row in initech_orders]
    assert len(oids) > len(set(oids))


def test_cli_main(tmp_path: Path):
    assert main(["--out", str(tmp_path / "out"), "--seed", "7"]) == 0
    assert (tmp_path / "out" / "manifest.json").exists()
