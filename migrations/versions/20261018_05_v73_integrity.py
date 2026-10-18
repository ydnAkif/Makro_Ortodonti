"""Preserve pricing, cancelled receipts and resumable monthly dispatch.

Revision ID: 20261018_05
Revises: 20261018_04
"""

from decimal import Decimal, ROUND_HALF_UP
import json
import re
from alembic import op
import sqlalchemy as sa

revision = "20261018_05"
down_revision = "20261018_04"
branch_labels = None
depends_on = None


def _money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _items(raw):
    try:
        value = json.loads(raw or "[]")
        return value if isinstance(value, list) and all(isinstance(i, dict) for i in value) else None
    except (ValueError, TypeError):
        return None


def _freeze(row, eur, usd):
    lines = []
    for raw, total, fallback in (
        (row["apparatus_type"], row["apparatus_price"], "İşlem"),
        (row["extra_addons"], row["extra_price"], "Diğer işlem"),
    ):
        total = _money(total)
        items = _items(raw)
        group = []
        if items:
            for item in items:
                if not str(item.get("name", "")).strip():
                    continue
                try:
                    price = Decimal(str(item.get("price", 0)))
                    rate = {"EUR": eur, "USD": usd}.get(item.get("currency", "TL"), Decimal("1"))
                    amount = _money(price * rate) if rate else Decimal("0.00")
                except ArithmeticError:
                    amount = Decimal("0.00")
                group.append(dict(name=str(item["name"]).strip(), amount=amount, is_adjustment=False))
        elif raw or total:
            name = str(raw or fallback).strip()
            if name.lower() in ("none", "null", "-", "[]"):
                name = fallback
            group.append(dict(name=name, amount=total, is_adjustment=False))
        difference = total - sum((i["amount"] for i in group), Decimal("0"))
        if difference and group and abs(difference) <= Decimal("0.01") * len(group):
            group[-1]["amount"] += difference
        elif difference:
            group.append(dict(name="Fiyat düzeltmesi", amount=_money(difference), is_adjustment=True))
        if row["is_remake"] and not row["total_price"]:
            for item in group:
                item["amount"] = Decimal("0.00")
        lines.extend(group)
    lines.sort(key=lambda item: item["is_adjustment"])
    return json.dumps(lines, ensure_ascii=False, default=str)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    additions = {
        "work_orders": {
            "eur_rate_applied": sa.Numeric(12, 4),
            "usd_rate_applied": sa.Numeric(12, 4),
            "line_items_json": sa.Text(),
        },
        "receipts": {
            "voided_at": sa.DateTime(),
            "voided_by_id": sa.Integer(),
            "void_reason": sa.String(500),
            "allocations_json": sa.Text(),
            "request_key": sa.String(64),
        },
        "einvoice_documents": {"source_digest": sa.String(64)},
    }
    for table, fields in additions.items():
        present = {column["name"] for column in inspector.get_columns(table)}
        for name, kind in fields.items():
            if name not in present:
                op.add_column(table, sa.Column(name, kind, nullable=True))
        if table == "receipts" and not any(
            index["name"] == "ix_receipts_request_key" for index in sa.inspect(bind).get_indexes(table)
        ):
            op.create_index("ix_receipts_request_key", table, ["request_key"], unique=True)
        if table == "receipts" and not any(
            index["name"] == "ix_receipts_voided_at" for index in sa.inspect(bind).get_indexes(table)
        ):
            op.create_index("ix_receipts_voided_at", table, ["voided_at"])
    if not inspector.has_table("receipt_sequences"):
        op.create_table(
            "receipt_sequences",
            sa.Column("year", sa.Integer(), primary_key=True),
            sa.Column("last_number", sa.Integer(), nullable=False),
        )
    if not inspector.has_table("dispatch_runs"):
        op.create_table(
            "dispatch_runs",
            sa.Column("period", sa.String(7), primary_key=True),
            sa.Column("state", sa.String(20), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("lease_until", sa.DateTime()),
            sa.Column("last_error", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )

    metadata = sa.MetaData()
    works = sa.Table("work_orders", metadata, autoload_with=bind)
    rates = sa.Table("exchange_rates", metadata, autoload_with=bind)
    historical = list(bind.execute(sa.select(rates).order_by(rates.c.rate_date, rates.c.id)).mappings())
    for row in bind.execute(sa.select(works).where(works.c.line_items_json.is_(None))).mappings():
        applicable = next((r for r in reversed(historical) if r["rate_date"] <= row["work_date"]), None)
        catalog = (_items(row["apparatus_type"]) or []) + (_items(row["extra_addons"]) or [])
        uses_eur = any(i.get("currency") == "EUR" for i in catalog)
        uses_usd = any(i.get("currency") == "USD" for i in catalog)
        eur = (
            row["eur_rate_applied"]
            or (row["exchange_rate_applied"] if uses_eur else None)
            or (applicable["eur_to_try"] if applicable else None)
        )
        usd = (
            row["usd_rate_applied"]
            or (row["exchange_rate_applied"] if uses_usd and not uses_eur else None)
            or (applicable["usd_to_try"] if applicable else None)
        )
        bind.execute(
            works.update()
            .where(works.c.id == row["id"])
            .values(eur_rate_applied=eur, usd_rate_applied=usd, line_items_json=_freeze(row, eur, usd))
        )
    numbers = list(bind.execute(sa.text("SELECT receipt_no FROM receipts")).scalars())
    # Previously deleted receipt numbers can still be reserved from creation audits.
    for raw in bind.execute(sa.text("SELECT changes_json FROM audit_logs WHERE entity_type='Receipt'")).scalars():
        try:
            values = json.loads(raw or "{}").get("receipt_no", {}).get("new", [])
            numbers.extend(values if isinstance(values, list) else [])
        except (ValueError, TypeError, AttributeError):
            continue
    maxima = {}
    for number in numbers:
        match = re.fullmatch(r"TF-(\d{4})-(\d+)", str(number))
        if match:
            year, value = map(int, match.groups())
            maxima[year] = max(maxima.get(year, 0), value)
    from sqlalchemy.dialects.sqlite import insert

    sequence = sa.Table("receipt_sequences", metadata, autoload_with=bind)
    for year, value in maxima.items():
        stmt = insert(sequence).values(year=year, last_number=value)
        bind.execute(
            stmt.on_conflict_do_update(
                index_elements=["year"], set_={"last_number": sa.func.max(sequence.c.last_number, value)}
            )
        )


def downgrade():
    bind = op.get_bind()
    # Old releases count every receipt as cash received; never silently restore that state.
    if bind.execute(sa.text("SELECT count(*) FROM receipts WHERE voided_at IS NOT NULL")).scalar():
        raise RuntimeError(
            "İptal edilmiş fişler var; finansal geçmiş korunmadan 7.3 öncesine dönülemez. Yedekten ayrı bir kopyaya geri yükleyin."
        )
    op.drop_table("dispatch_runs")
    op.drop_table("receipt_sequences")
    op.drop_column("einvoice_documents", "source_digest")
    op.drop_index("ix_receipts_voided_at", table_name="receipts")
    op.drop_index("ix_receipts_request_key", table_name="receipts")
    for column in ("request_key", "allocations_json", "void_reason", "voided_by_id", "voided_at"):
        op.drop_column("receipts", column)
    for column in ("line_items_json", "usd_rate_applied", "eur_rate_applied"):
        op.drop_column("work_orders", column)
