"""Canonical schema normalizers and model validation."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from cip.canonical import (
    CanonicalCustomer,
    CanonicalOrder,
    CanonicalTransaction,
    parse_currency,
    parse_date,
    parse_email,
    parse_money,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2018-03-23", date(2018, 3, 23)),
        ("20180304", date(2018, 3, 4)),
        ("25/12/2018", date(2018, 12, 25)),
        ("05-02-18", date(2018, 2, 5)),
        ("15/APR/2017", date(2017, 4, 15)),
        ("12/28/2017", date(2017, 12, 28)),
        ("OCT 3, 2016", date(2016, 10, 3)),
        ("(01/02/2019)", date(2019, 2, 1)),
        (None, None),
        ("", None),
    ],
)
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_parse_date_rejects_garbage():
    with pytest.raises(ValueError, match="unparseable date"):
        parse_date("13/40/2022")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$1,007.50", Decimal("1007.50")),
        ("USD 12.3", Decimal("12.30")),
        ("€9.99", Decimal("9.99")),
        ("12.50-", Decimal("-12.50")),
        (12.5, Decimal("12.50")),
        (Decimal("1.234"), Decimal("1.23")),
        (None, None),
        ("", None),
    ],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_parse_money_rejects_non_finite():
    with pytest.raises(ValueError, match="non-finite"):
        parse_money(Decimal("NaN"))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("usd", "USD"),
        ("RM", "MYR"),
        ("EUR", "EUR"),
        (None, None),
    ],
)
def test_parse_currency(raw, expected):
    assert parse_currency(raw) == expected


def test_parse_email_normalizes():
    assert parse_email("  Ada.Lovelace@Example.COM ") == "ada.lovelace@example.com"


def test_customer_from_messy_input():
    customer = CanonicalCustomer(
        external_id="  ACM-1 ",
        email="Ada.Lovelace@Example.COM",
        full_name="  Ada   Lovelace ",
        phone="(555) 0100",
        country="us",
        status="Active",
        created_at="03/15/2023",
    )
    assert customer.external_id == "ACM-1"
    assert customer.email == "ada.lovelace@example.com"
    assert customer.full_name == "Ada Lovelace"
    assert customer.country == "US"
    assert customer.status == "active"
    assert customer.created_at == date(2023, 3, 15)


def test_order_and_transaction_round_trip():
    order = CanonicalOrder(
        external_id="ORD-1",
        customer_external_id="ACM-1",
        order_date="2023-01-02",
        currency="usd",
        total_amount="$10.5",
        status="Confirmed",
    )
    assert order.total_amount == Decimal("10.50")
    assert order.currency == "USD"
    assert order.status == "confirmed"

    txn = CanonicalTransaction(
        external_id="TXN-1",
        order_external_id="ORD-1",
        amount="10.50",
        currency="USD",
        transaction_date="02/01/2023",
        payment_method="Card",
        status="Posted",
    )
    assert txn.payment_method == "card"
    assert txn.model_dump()["amount"] == Decimal("10.50")


def test_unknown_field_forbidden_and_model_frozen():
    with pytest.raises(ValidationError):
        CanonicalCustomer(
            external_id="1",
            email="a@b.co",
            full_name="A",
            unexpected="nope",
        )
    customer = CanonicalCustomer(external_id="1", email="a@b.co", full_name="A")
    with pytest.raises(ValidationError):
        customer.full_name = "B"


def test_invalid_status_names_the_field():
    with pytest.raises(ValidationError, match="status"):
        CanonicalCustomer(external_id="1", email="a@b.co", full_name="A", status="bananas")
