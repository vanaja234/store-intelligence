from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def load_pos_transactions(path: str | Path = "data/pos_transactions.csv") -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        return []
    with file_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        return []

    if {"transaction_id", "timestamp", "basket_value_inr"}.issubset(rows[0]):
        return _load_challenge_schema(rows)

    if {"invoice_number", "order_date", "order_time", "store_id", "NMV"}.issubset(rows[0]):
        return _aggregate_purplle_pos(rows)

    if {"order_id", "order_date", "order_time", "store_id", "total_amount"}.issubset(rows[0]):
        return _aggregate_sample_pos(rows)

    raise ValueError(f"Unsupported POS schema in {file_path}")


def _load_challenge_schema(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for row in rows:
        row["timestamp_dt"] = parse_ts(row["timestamp"])
        row["basket_value_inr"] = float(row["basket_value_inr"])
    return rows


def _parse_purplle_datetime(order_date: str, order_time: str) -> datetime:
    # POS export dates are local store dates. Store is Brigade Road, Bangalore.
    local = datetime.strptime(f"{order_date} {order_time}", "%d-%m-%Y %H:%M:%S")
    ist = timezone(timedelta(hours=5, minutes=30))
    return local.replace(tzinfo=ist).astimezone(timezone.utc)


def _aggregate_purplle_pos(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    invoices: dict[str, dict[str, Any]] = {}
    for row in rows:
        invoice_number = row["invoice_number"]
        invoice = invoices.setdefault(
            invoice_number,
            {
                "store_id": row["store_id"],
                "transaction_id": invoice_number,
                "timestamp": _parse_purplle_datetime(row["order_date"], row["order_time"])
                .isoformat()
                .replace("+00:00", "Z"),
                "basket_value_inr": 0.0,
                "departments": set(),
            },
        )
        invoice["basket_value_inr"] += float(row.get("NMV") or row.get("total_amount") or 0)
        if row.get("dep_name"):
            invoice["departments"].add(row["dep_name"])

    output = []
    for invoice in invoices.values():
        invoice["basket_value_inr"] = round(invoice["basket_value_inr"], 2)
        invoice["timestamp_dt"] = parse_ts(invoice["timestamp"])
        invoice["departments"] = sorted(invoice["departments"])
        output.append(invoice)
    return sorted(output, key=lambda row: row["timestamp"])


def _aggregate_sample_pos(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    baskets: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["store_id"], row["order_date"], row["order_time"])
        basket = baskets.setdefault(
            key,
            {
                "store_id": row["store_id"],
                "transaction_id": f"{row['store_id']}_{row['order_date']}_{row['order_time']}",
                "timestamp": _parse_purplle_datetime(row["order_date"], row["order_time"])
                .isoformat()
                .replace("+00:00", "Z"),
                "basket_value_inr": 0.0,
                "brands": set(),
            },
        )
        basket["basket_value_inr"] += float(row.get("total_amount") or 0)
        if row.get("brand_name"):
            basket["brands"].add(row["brand_name"])

    output = []
    for basket in baskets.values():
        basket["basket_value_inr"] = round(basket["basket_value_inr"], 2)
        basket["timestamp_dt"] = parse_ts(basket["timestamp"])
        basket["brands"] = sorted(basket["brands"])
        output.append(basket)
    return sorted(output, key=lambda row: row["timestamp"])
