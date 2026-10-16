"""Seed data and migration utilities."""

from __future__ import annotations

import os
import secrets
from datetime import date
from typing import Any

import bcrypt
from sqlalchemy.orm import Session, scoped_session

from app.constants import TREATMENT_CATALOG

from .models import (
    ExchangeRate,
    Party,
    PartyType,
    Settings,
    Treatment,
    User,
)


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _is_valid_bcrypt_hash(password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        bcrypt.checkpw(b"__probe__", password_hash.encode("utf-8"))
        return True
    except ValueError:
        return False


def _resolve_admin_password() -> tuple[str, bool]:
    env_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "").strip()
    is_debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    is_testing = (
        os.environ.get("TESTING", "false").lower() == "true" or os.environ.get("PYTEST_CURRENT_TEST") is not None
    )

    if env_password:
        if (
            (len(env_password) < 12 or env_password.lower() in ("admin123", "admin", "123456", "password"))
            and not is_debug
            and not is_testing
        ):
            random_pw = secrets.token_urlsafe(12)
            print("\n[CRITICAL SECURITY WARNING] Weak DEFAULT_ADMIN_PASSWORD rejected in production!")
            print(f"Generating a random secure one-time password instead: {random_pw}\n")
            return random_pw, True
        return env_password, False
    return secrets.token_urlsafe(12), True


def _seed_parties(session: Session | scoped_session[Any]) -> None:
    """Insert a small set of synthetic dentist parties for demos and tests.

    IMPORTANT: every entry below is intentionally fictional. Real customer data
    (dentist names, phone numbers, tax IDs, patient names) must never be committed
    to this repository: it is personal data under KVKK, and a public or shared
    remote would expose the clinic's full customer list to anyone with access.

    Production dentist records are created through the UI, imported from Excel, or
    restored from a verified database backup (``flask --app run:app db-tools backup``)
    — never seeded from source code. The function stays idempotent so re-running
    ``db-tools seed`` on a populated database is a no-op.
    """
    sample_parties = [
        Party(party_type=PartyType.DENTIST, name="Alicia Demir", phone="+905550000001"),
        Party(party_type=PartyType.DENTIST, name="Berk Yalçın", phone="+905550000002"),
        Party(party_type=PartyType.DENTIST, name="Cem Arslanoğlu", phone="+905550000003"),
        Party(party_type=PartyType.DENTIST, name="Deniz Karaca", phone="+905550000004"),
        Party(party_type=PartyType.DENTIST, name="Elif Tunç", phone="+905550000005"),
        Party(party_type=PartyType.DENTIST, name="Ferhat Şahin", phone="+905550000006"),
        Party(party_type=PartyType.DENTIST, name="Gökçe Ünal", phone="+905550000007"),
        Party(party_type=PartyType.DENTIST, name="Hakan Öz", phone="+905550000008"),
        Party(party_type=PartyType.DENTIST, name="İrem Çelik", phone="+905550000009"),
        Party(party_type=PartyType.DENTIST, name="Jale Doğan", phone="+905550000010"),
        Party(party_type=PartyType.DENTIST, name="Kaan Erdem", phone="+905550000011"),
        Party(party_type=PartyType.DENTIST, name="Leyla Aksu", phone="+905550000012"),
    ]
    session.add_all(sample_parties)


def seed_sample_data() -> str | None:
    """Seed sample data using Flask-SQLAlchemy session. Must be called inside app context."""
    from app.extensions import db

    generated_password: str | None = None
    has_seed_data = db.session.execute(db.select(Treatment).limit(1)).scalar_one_or_none() is not None

    if has_seed_data:
        admin_user = db.session.execute(db.select(User).where(User.username == "admin")).scalar_one_or_none()

        if admin_user is None:
            admin_password, is_generated = _resolve_admin_password()
            db.session.add(
                User(
                    username="admin",
                    password_hash=_hash_password(admin_password),
                    full_name="Admin",
                    role=User.ROLE_ADMIN,
                )
            )
            db.session.commit()
            if is_generated:
                generated_password = admin_password
        elif not _is_valid_bcrypt_hash(admin_user.password_hash):
            admin_password, is_generated = _resolve_admin_password()
            admin_user.password_hash = _hash_password(admin_password)
            db.session.commit()
            if is_generated:
                generated_password = admin_password

        has_parties = db.session.execute(db.select(Party).limit(1)).scalar_one_or_none() is not None
        if not has_parties:
            _seed_parties(db.session)
            db.session.commit()

        return generated_password

    treatments = [
        Treatment(name=name, category=category, price_eur=price, currency=currency)
        for name, category, price, currency in TREATMENT_CATALOG
    ]

    settings_defaults = Settings.DEFAULTS.copy()
    settings_defaults["invoice_next_number"] = "1"

    admin_password, is_generated = _resolve_admin_password()
    admin_user = User(
        username="admin",
        password_hash=_hash_password(admin_password),
        full_name="Admin",
        role=User.ROLE_ADMIN,
    )

    sample_rate = ExchangeRate(
        rate_date=date.today(),
        eur_to_try=37.50,
        source="ecb",
    )

    db.session.add_all(treatments)

    existing_settings = {s.key for s in db.session.execute(db.select(Settings)).scalars().all()}
    new_settings = [Settings(key=k, value=v) for k, v in settings_defaults.items() if k not in existing_settings]
    if new_settings:
        db.session.add_all(new_settings)

    db.session.add(admin_user)

    existing_rate = db.session.execute(
        db.select(ExchangeRate).where(
            ExchangeRate.rate_date == date.today(),
            ExchangeRate.source == "ecb",
        )
    ).scalar_one_or_none()
    if not existing_rate:
        db.session.add(sample_rate)

    _seed_parties(db.session)
    db.session.commit()

    if is_generated:
        generated_password = admin_password
    return generated_password
