"""Generate synthetic, deliberately messy per-tenant source files.

    uv run cip-generate-synthetic                  # writes under data/synthetic/
    uv run cip-generate-synthetic --out /tmp/demo --seed 42

Three fictional tenants ship with different source shapes:

  - acme_crm     : CRM-ish JSON (camelCase keys, US dates, "$1,234.56")
  - globex_billing: CSV with snake_case and day-first dates ("25/12/2023")
  - initech_ledger: CSV with terse column names, accounting negatives ("12.50-"),
                    and intentional duplicates / blanks

Nothing here is real personal data. Names and emails are fabricated from fixed
lists under a seeded RNG so re-runs produce identical files.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

GENERATOR_SEED = 42

FIRST_NAMES = (
    "Ava",
    "Noah",
    "Mia",
    "Liam",
    "Zoe",
    "Eli",
    "Nora",
    "Owen",
    "Ivy",
    "Kai",
    "Priya",
    "Omar",
    "Sofia",
    "Diego",
    "Hana",
)
LAST_NAMES = (
    "Nguyen",
    "Patel",
    "Garcia",
    "Kim",
    "Silva",
    "Anders",
    "Okoye",
    "Rossi",
    "Chen",
    "Baker",
    "Hughes",
    "Singh",
    "Cohen",
    "Dubois",
    "Sato",
)
DOMAINS = ("example.com", "example.org", "example.net", "mail.test")
COUNTRIES = ("US", "GB", "IN", "DE", "CA", "AU", "SG", "BR")


@dataclass(frozen=True)
class TenantSpec:
    slug: str
    name: str
    customer_count: int
    orders_per_customer: tuple[int, int]
    # Fraction of rows that should be deliberately bad / messy for later quarantine demos.
    mess_rate: float


TENANTS: tuple[TenantSpec, ...] = (
    TenantSpec("acme", "Acme CRM", customer_count=40, orders_per_customer=(1, 3), mess_rate=0.12),
    TenantSpec(
        "globex", "Globex Billing", customer_count=35, orders_per_customer=(1, 4), mess_rate=0.15
    ),
    TenantSpec(
        "initech", "Initech Ledger", customer_count=30, orders_per_customer=(0, 3), mess_rate=0.2
    ),
)


def _name(rng: random.Random) -> tuple[str, str]:
    return rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)


def _email(rng: random.Random, first: str, last: str, index: int) -> str:
    domain = rng.choice(DOMAINS)
    # Mix casing and separators the way real exports often do.
    local = f"{first}.{last}{index}".lower()
    if rng.random() < 0.3:
        local = f"{first[0]}{last}{index}".upper()
    elif rng.random() < 0.5:
        local = f"{first}_{last}_{index}".lower()
    return f"{local}@{domain}"


def _phone(rng: random.Random) -> str | None:
    if rng.random() < 0.15:
        return None
    if rng.random() < 0.3:
        return f"+1 ({rng.randint(200, 999)}) {rng.randint(200, 999)}-{rng.randint(1000, 9999)}"
    return f"{rng.randint(2000000000, 9999999999)}"


def _amount(rng: random.Random) -> float:
    return round(rng.uniform(5, 2500), 2)


def _day(rng: random.Random, start: date = date(2022, 1, 1), span_days: int = 900) -> date:
    return start + timedelta(days=rng.randint(0, span_days))


def _format_us(d: date) -> str:
    return d.strftime("%m/%d/%Y")


def _format_eu(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _format_iso(d: date) -> str:
    return d.isoformat()


def _format_money_usd(amount: float, rng: random.Random) -> str:
    if rng.random() < 0.4:
        return f"${amount:,.2f}"
    if rng.random() < 0.5:
        return f"USD {amount:.2f}"
    return f"{amount:.2f}"


def _format_money_eu(amount: float, rng: random.Random) -> str:
    # European-ish: comma as decimal separator sometimes, or plain.
    if rng.random() < 0.35:
        whole, frac = f"{amount:.2f}".split(".")
        return f"EUR {int(whole):,}".replace(",", ".") + f",{frac}"
    if rng.random() < 0.5:
        return f"€{amount:.2f}"
    return f"{amount:.2f}"


def _format_money_accounting(amount: float, rng: random.Random) -> str:
    if rng.random() < 0.2:
        # Trailing minus used by some ledgers for debits/refunds.
        return f"{amount:.2f}-"
    if rng.random() < 0.3:
        return f"{amount:,.2f}"
    return f"{amount:.2f}"


def generate_acme(rng: random.Random, spec: TenantSpec) -> dict[str, Any]:
    """JSON payload shaped like a CRM export (camelCase, nested address sometimes missing)."""
    customers: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    transactions: list[dict[str, Any]] = []

    for i in range(spec.customer_count):
        first, last = _name(rng)
        cust_id = f"ACM-{1000 + i}"
        row: dict[str, Any] = {
            "customerId": cust_id,
            "emailAddress": _email(rng, first, last, i),
            "fullName": f"{first} {last}",
            "phoneNumber": _phone(rng),
            "countryCode": rng.choice(COUNTRIES),
            "accountStatus": rng.choice(["Active", "Inactive", "Pending", "active"]),
            "createdOn": _format_us(_day(rng)),
        }
        if rng.random() < spec.mess_rate:
            # Blank email or impossible date — mapping/quarantine fuel for later milestones.
            if rng.random() < 0.5:
                row["emailAddress"] = ""
            else:
                row["createdOn"] = "13/40/2022"
        customers.append(row)

        for j in range(rng.randint(*spec.orders_per_customer)):
            order_id = f"ORD-{cust_id}-{j + 1}"
            amount = _amount(rng)
            order_date = _day(rng)
            orders.append(
                {
                    "orderId": order_id,
                    "customerId": cust_id,
                    "orderedAt": _format_us(order_date),
                    "currencyCode": "USD",
                    "orderTotal": _format_money_usd(amount, rng),
                    "orderStatus": rng.choice(["Confirmed", "Shipped", "Delivered", "cancelled"]),
                }
            )
            transactions.append(
                {
                    "txnId": f"TXN-{order_id}",
                    "orderId": order_id,
                    "txnAmount": _format_money_usd(amount, rng),
                    "currencyCode": "usd",
                    "txnDate": _format_iso(order_date + timedelta(days=rng.randint(0, 3))),
                    "method": rng.choice(["Card", "ACH", "Wire", "card"]),
                    "txnStatus": rng.choice(["Posted", "Pending", "Failed"]),
                }
            )

    # Intentional duplicate customer id with a slightly different email.
    if customers:
        dup = dict(customers[0])
        dup["emailAddress"] = "duplicate+" + str(dup["emailAddress"])
        customers.append(dup)

    return {"customers": customers, "orders": orders, "transactions": transactions}


def generate_globex(rng: random.Random, spec: TenantSpec) -> dict[str, list[dict[str, str]]]:
    """CSV-oriented rows: snake_case, day-first dates, mixed EUR formatting."""
    customers: list[dict[str, str]] = []
    orders: list[dict[str, str]] = []
    transactions: list[dict[str, str]] = []

    for i in range(spec.customer_count):
        first, last = _name(rng)
        cust_id = f"GX{2000 + i}"
        row = {
            "cust_id": cust_id,
            "email": _email(rng, first, last, i),
            "name": f"{last}, {first}",  # "Last, First" — different from Acme
            "mobile": _phone(rng) or "",
            "country": rng.choice(COUNTRIES).lower(),
            "status": rng.choice(["active", "churned", "inactive"]),
            "signup_date": _format_eu(_day(rng)),
        }
        if rng.random() < spec.mess_rate:
            row["email"] = "not-an-email"
        customers.append(row)

        for j in range(rng.randint(*spec.orders_per_customer)):
            order_id = f"GXO-{cust_id}-{j + 1}"
            amount = _amount(rng)
            order_date = _day(rng)
            orders.append(
                {
                    "order_id": order_id,
                    "cust_id": cust_id,
                    "order_date": _format_eu(order_date),
                    "ccy": "EUR",
                    "amount": _format_money_eu(amount, rng),
                    "status": rng.choice(["confirmed", "shipped", "returned", "pending"]),
                }
            )
            transactions.append(
                {
                    "payment_id": f"GXP-{order_id}",
                    "order_id": order_id,
                    "amount": _format_money_eu(amount, rng),
                    "ccy": "EUR",
                    "paid_on": _format_eu(order_date),
                    "pay_method": rng.choice(["card", "wire", "other"]),
                    "status": rng.choice(["posted", "refunded", "failed"]),
                }
            )

    return {"customers": customers, "orders": orders, "transactions": transactions}


def generate_initech(rng: random.Random, spec: TenantSpec) -> dict[str, list[dict[str, str]]]:
    """Terse ledger columns, accounting negatives, blanks, duplicate order ids."""
    customers: list[dict[str, str]] = []
    orders: list[dict[str, str]] = []
    transactions: list[dict[str, str]] = []

    for i in range(spec.customer_count):
        first, last = _name(rng)
        cust_id = f"IN{i:04d}"
        customers.append(
            {
                "id": cust_id,
                "mail": _email(rng, first, last, i),
                "nm": f"{first} {last}",
                "ph": _phone(rng) or "",
                "ctry": rng.choice(COUNTRIES),
                "st": rng.choice(["A", "I", "active", "inactive"]),  # mixed vocab
                "dt": _day(rng).strftime("%Y%m%d"),
            }
        )

        for j in range(rng.randint(*spec.orders_per_customer)):
            order_id = f"INO{i:04d}{j + 1}"
            amount = _amount(rng)
            order_date = _day(rng)
            orders.append(
                {
                    "oid": order_id,
                    "cid": cust_id,
                    "odt": order_date.strftime("%d-%b-%Y"),
                    "cur": "usd",
                    "amt": _format_money_accounting(amount, rng),
                    "st": rng.choice(["pending", "confirmed", "cancelled"]),
                }
            )
            transactions.append(
                {
                    "tid": f"T{order_id}",
                    "oid": order_id,
                    "amt": _format_money_accounting(amount, rng),
                    "cur": "USD",
                    "tdt": _format_iso(order_date),
                    "pm": rng.choice(["card", "check", "ach", ""]),
                    "st": rng.choice(["posted", "void", "pending"]),
                }
            )

    # Duplicate order row (same oid) — idempotency / quarantine material later.
    if orders:
        orders.append(dict(orders[0]))

    # Blank required fields.
    if rng.random() < 1.0 and customers:
        broken = dict(customers[0])
        broken["id"] = f"IN{spec.customer_count:04d}"
        broken["mail"] = ""
        broken["nm"] = ""
        customers.append(broken)

    return {"customers": customers, "orders": orders, "transactions": transactions}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_dataset(out_dir: Path, seed: int = GENERATOR_SEED) -> dict[str, Any]:
    """Write all tenant fixtures under out_dir and return a small manifest."""
    rng = random.Random(seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, Any] = {"seed": seed, "tenants": []}

    # Acme: one JSON file with three arrays.
    acme_spec = TENANTS[0]
    acme = generate_acme(rng, acme_spec)
    acme_path = out_dir / "acme" / "crm_export.json"
    _write_json(acme_path, acme)
    manifest["tenants"].append(
        {
            "slug": acme_spec.slug,
            "name": acme_spec.name,
            "format": "json",
            "path": str(acme_path),
            "counts": {k: len(v) for k, v in acme.items()},
        }
    )

    # Globex: three CSVs.
    globex_spec = TENANTS[1]
    globex = generate_globex(rng, globex_spec)
    globex_dir = out_dir / "globex"
    for entity, rows in globex.items():
        _write_csv(globex_dir / f"{entity}.csv", rows)
    manifest["tenants"].append(
        {
            "slug": globex_spec.slug,
            "name": globex_spec.name,
            "format": "csv",
            "path": str(globex_dir),
            "counts": {k: len(v) for k, v in globex.items()},
        }
    )

    # Initech: three CSVs with terse headers.
    initech_spec = TENANTS[2]
    initech = generate_initech(rng, initech_spec)
    initech_dir = out_dir / "initech"
    for entity, rows in initech.items():
        _write_csv(initech_dir / f"{entity}.csv", rows)
    manifest["tenants"].append(
        {
            "slug": initech_spec.slug,
            "name": initech_spec.name,
            "format": "csv",
            "path": str(initech_dir),
            "counts": {k: len(v) for k, v in initech.items()},
        }
    )

    _write_json(out_dir / "manifest.json", manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic messy tenant source data.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/synthetic"),
        help="Output directory (default: data/synthetic)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=GENERATOR_SEED,
        help=f"RNG seed (default: {GENERATOR_SEED})",
    )
    args = parser.parse_args(argv)
    manifest = generate_dataset(args.out, seed=args.seed)
    print(f"Wrote synthetic data to {args.out} (seed={manifest['seed']})")
    for tenant in manifest["tenants"]:
        print(f"  {tenant['slug']}: {tenant['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
