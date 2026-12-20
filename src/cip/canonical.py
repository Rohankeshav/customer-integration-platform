"""Canonical customer / order / transaction schemas and shared normalizers.

Every connector eventually maps into these models. Putting normalization here means
raw labels, mapped rows and (later) API payloads are cleaned by the same code.

Normalization rules (plain English):
  - Text: collapse internal whitespace, strip ends; blank becomes None.
  - Email: lower-case, strip; must contain one `@` with non-empty local and domain.
  - Dates: try year-first, then day-first, then month-first formats; store as date.
  - Money: strip currency symbols/codes and thousands separators; Decimal quantized
    to cents (half-up). Reject NaN/Infinity.
  - Currency: upper-case ISO-like 3-letter codes (we do not look up every ISO 4217
    code yet; length and alphabet are the gate).
  - Status: lower-case snake-ish tokens from a small allow-list per entity.

`extra="forbid"` so an unexpected key is an error (catches mapping bugs early).
`frozen=True` so a validated record is a value, not something mutated downstream.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

DATE_FORMATS: tuple[str, ...] = (
    # Year-first (unambiguous)
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y%m%d",
    # Day-first (common outside the US)
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d/%b/%Y",
    # Month-first (US-style); tried last so 05/02/2018 stays 5 Feb when day-first works
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
)

MONEY_STRIP = re.compile(r"[,\s]")
CURRENCY_SYMBOLS = ("$", "€", "£", "¥", "₹")
CURRENCY_CODES_PREFIX = ("USD", "EUR", "GBP", "INR", "JPY", "CAD", "AUD", "MYR", "RM")

CUSTOMER_STATUSES = frozenset({"active", "inactive", "churned", "pending"})
ORDER_STATUSES = frozenset(
    {"pending", "confirmed", "shipped", "delivered", "cancelled", "returned"}
)
TRANSACTION_STATUSES = frozenset({"pending", "posted", "failed", "refunded", "void"})
PAYMENT_METHODS = frozenset({"card", "ach", "wire", "cash", "check", "other"})

CENTS = Decimal("0.01")


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    cleaned = " ".join(value.split()).strip()
    return cleaned or None


def parse_email(value: Any) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    email = text.lower()
    if email.count("@") != 1:
        raise ValueError(f"invalid email: {value!r}")
    local, domain = email.split("@")
    if not local or not domain or "." not in domain:
        raise ValueError(f"invalid email: {value!r}")
    return email


def parse_date(value: Any) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = clean_text(value)
    if text is None:
        return None
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unparseable date: {value!r}")


def parse_money(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, float):
        # str() avoids the binary expansion of the float littering the Decimal.
        amount = Decimal(str(value))
    else:
        text = clean_text(value)
        if text is None:
            return None
        upper = text.upper()
        for code in CURRENCY_CODES_PREFIX:
            if upper.startswith(code):
                text = text[len(code) :]
                break
        for symbol in CURRENCY_SYMBOLS:
            text = text.replace(symbol, "")
        text = MONEY_STRIP.sub("", text.strip())
        if text.endswith("-") and text[:-1].replace(".", "", 1).isdigit():
            # Accounting style: "12.50-" means negative.
            text = "-" + text[:-1]
        try:
            amount = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"unparseable money: {value!r}") from exc
    if not amount.is_finite():
        raise ValueError(f"non-finite money: {value!r}")
    return amount.quantize(CENTS, rounding=ROUND_HALF_UP)


def parse_currency(value: Any) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    code = text.upper().replace("RM", "MYR")
    if len(code) != 3 or not code.isalpha():
        raise ValueError(f"invalid currency code: {value!r}")
    return code


def parse_status(value: Any, allowed: frozenset[str]) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    normalized = text.lower().replace(" ", "_").replace("-", "_")
    if normalized not in allowed:
        raise ValueError(f"status must be one of {sorted(allowed)}, got {value!r}")
    return normalized


class CanonicalModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CanonicalCustomer(CanonicalModel):
    """One person or company in the tenant's customer list."""

    external_id: str = Field(min_length=1, max_length=128)
    email: str
    full_name: str = Field(min_length=1, max_length=255)
    phone: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    status: str = "active"
    created_at: dt.date | None = None

    @field_validator("external_id", "full_name", "phone", mode="before")
    @classmethod
    def _text(cls, value: Any) -> str | None:
        return clean_text(value)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: Any) -> str | None:
        return parse_email(value)

    @field_validator("country", mode="before")
    @classmethod
    def _country(cls, value: Any) -> str | None:
        text = clean_text(value)
        if text is None:
            return None
        code = text.upper()
        if len(code) != 2 or not code.isalpha():
            raise ValueError(f"invalid country code: {value!r}")
        return code

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, value: Any) -> str | None:
        return parse_status(value, CUSTOMER_STATUSES)

    @field_validator("created_at", mode="before")
    @classmethod
    def _created_at(cls, value: Any) -> dt.date | None:
        return parse_date(value)


class CanonicalOrder(CanonicalModel):
    """A purchase belonging to a customer."""

    external_id: str = Field(min_length=1, max_length=128)
    customer_external_id: str = Field(min_length=1, max_length=128)
    order_date: dt.date
    currency: str
    total_amount: Decimal
    status: str = "pending"

    @field_validator("external_id", "customer_external_id", mode="before")
    @classmethod
    def _text(cls, value: Any) -> str | None:
        return clean_text(value)

    @field_validator("order_date", mode="before")
    @classmethod
    def _order_date(cls, value: Any) -> dt.date | None:
        return parse_date(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> str | None:
        return parse_currency(value)

    @field_validator("total_amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Decimal | None:
        return parse_money(value)

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, value: Any) -> str | None:
        return parse_status(value, ORDER_STATUSES)


class CanonicalTransaction(CanonicalModel):
    """A payment (or refund) against an order."""

    external_id: str = Field(min_length=1, max_length=128)
    order_external_id: str = Field(min_length=1, max_length=128)
    amount: Decimal
    currency: str
    transaction_date: dt.date
    payment_method: str | None = None
    status: str = "posted"

    @field_validator("external_id", "order_external_id", mode="before")
    @classmethod
    def _text(cls, value: Any) -> str | None:
        return clean_text(value)

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Decimal | None:
        return parse_money(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> str | None:
        return parse_currency(value)

    @field_validator("transaction_date", mode="before")
    @classmethod
    def _txn_date(cls, value: Any) -> dt.date | None:
        return parse_date(value)

    @field_validator("payment_method", mode="before")
    @classmethod
    def _payment_method(cls, value: Any) -> str | None:
        return parse_status(value, PAYMENT_METHODS)

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, value: Any) -> str | None:
        return parse_status(value, TRANSACTION_STATUSES)
