"""Yedek doğrulaması ve `flask db-tools backup` CLI komutu için testler."""

from __future__ import annotations

import sqlite3

import pytest

import app.services.backup_service as svc


@pytest.fixture()
def fake_db(tmp_path, monkeypatch):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    db_file = tmp_path / "fake.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t (v) VALUES ('merhaba')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(svc, "_backup_dir", lambda: backup_dir)
    monkeypatch.setattr(svc, "_db_path", lambda: db_file)
    return backup_dir


def test_verify_backup_accepts_valid_database(fake_db, app):
    with app.app_context():
        dest = svc.create_backup()
    assert svc.verify_backup(dest) is True


def test_backup_contains_source_rows(fake_db, app):
    with app.app_context():
        dest = svc.create_backup()
    conn = sqlite3.connect(str(dest))
    try:
        assert conn.execute("SELECT v FROM t").fetchone() == ("merhaba",)
    finally:
        conn.close()


def test_verify_backup_rejects_garbage_file(tmp_path):
    bogus = tmp_path / "bogus.db"
    bogus.write_bytes(b"bu bir sqlite dosyasi degil" * 50)
    assert svc.verify_backup(bogus) is False


def test_verify_backup_rejects_missing_file(tmp_path):
    assert svc.verify_backup(tmp_path / "yok.db") is False


def test_corrupt_backup_is_deleted_and_raises(fake_db, app, monkeypatch):
    monkeypatch.setattr(svc, "verify_backup", lambda path: False)
    with app.app_context():
        with pytest.raises(RuntimeError, match="doğrulaması başarısız"):
            svc.create_backup()
    assert list(fake_db.glob("makroortodonti_*.db")) == []


def test_cli_backup_command_creates_verified_backup(fake_db, app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db-tools", "backup"])
    assert result.exit_code == 0, result.output
    assert "Yedek alındı ve doğrulandı" in result.output
    assert len(list(fake_db.glob("makroortodonti_*.db"))) == 1


def test_cli_backup_command_reports_failure(app, monkeypatch):
    def boom():
        raise FileNotFoundError("veritabanı yok")

    monkeypatch.setattr(svc, "create_backup", boom)
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db-tools", "backup"])
    assert result.exit_code == 1
    assert "yedek alınamadı" in result.output


def test_backups_in_same_second_do_not_overwrite(fake_db, app):
    with app.app_context():
        first = svc.create_backup()
        second = svc.create_backup()
        assert first != second
        assert svc.verify_backup(first) and svc.verify_backup(second)
        assert len(svc.list_backups()) == 2
        assert svc.latest_backup_time() is not None


def test_backup_name_collision_preserves_existing_file(fake_db, app, monkeypatch):
    from datetime import datetime

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 10, 18, 2, 0, 0, 123456)

    monkeypatch.setattr(svc, "datetime", FrozenDatetime)
    with app.app_context():
        first = svc.create_backup()
        before = first.read_bytes()
        with pytest.raises(FileExistsError):
            svc.create_backup()
        assert first.read_bytes() == before and svc.verify_backup(first)
