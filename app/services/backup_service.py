"""Veritabanı yedekleme servisi.

SQLite veritabanını `data/backups/` klasörüne kopyalar.
Her yedeğin dosya adı: makroortodonti_YYYYMMDD_HHMMSS_microseconds.db

Otomatik yedekleme:  her gece saat 02:00'de scheduler tarafından çağrılır.
Elle yedekleme:      /settings/backup/create  POST endpoint'inden tetiklenir.
İndirme:             /settings/backup/download/<filename> GET endpoint'inden.
"""

import logging
import re
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Yedek dosya adı güvenlik filtresi (path traversal engellemek için)
_SAFE_FILENAME_RE = re.compile(r"^makroortodonti_\d{8}_\d{6}(?:_\d{6})?\.db$")

BACKUP_KEEP = 30  # saklanacak maksimum yedek sayısı


def _data_dir() -> Path:
    """data/ klasörünün tam yolu."""
    return Path(__file__).resolve().parent.parent.parent / "data"


def _backup_dir() -> Path:
    from flask import current_app, has_app_context

    configured = current_app.config.get("BACKUP_DIR") if has_app_context() else None
    d = Path(configured) if configured else _data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _db_path() -> Path | None:
    """SQLAlchemy URI'sinden SQLite dosya yolunu çıkar."""
    try:
        from app.extensions import db

        uri: str = db.engine.url.database or ""
        if uri and uri != ":memory:":
            return Path(uri).resolve()
    except Exception:
        pass
    # Fallback: varsayılan konum
    candidate = _data_dir() / "makroortodonti.db"
    return candidate if candidate.exists() else None


def verify_backup(path: Path) -> bool:
    """Yedek dosyasının sağlam bir SQLite veritabanı olduğunu doğrular."""
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def create_backup() -> Path:
    """Veritabanının anlık yedeğini alır ve yedek dosyasının yolunu döndürür.

    Dosya kopyalamak yerine sqlite3'ün `.backup()` API'si kullanılır; bu API
    WAL modunda bile tutarlı bir snapshot üretir. Yedek alındıktan sonra
    `PRAGMA integrity_check` ile doğrulanır; bozuksa dosya silinir ve hata
    fırlatılır (böylece bozuk bir yedek eski sağlam yedeklerin yerini almaz).
    """
    source = _db_path()
    if not source or not source.exists():
        raise FileNotFoundError(f"Veritabanı dosyası bulunamadı: {source!s}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest = _backup_dir() / f"makroortodonti_{stamp}.db"
    # Windows görevi ile uygulama 02:00'de birlikte çalışabilir. Var olan
    # yedeği asla açıp üzerine yazma; dosya adını atomik olarak ayır.
    with dest.open("xb"):
        pass

    import sqlite3

    try:
        src_conn = sqlite3.connect(str(source))
        try:
            dst_conn = sqlite3.connect(str(dest))
            try:
                src_conn.backup(dst_conn)
                # Kaynağın WAL yan dosyalarını taşımayan tek dosyalık yedek.
                dst_conn.execute("PRAGMA journal_mode=DELETE")
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    if not verify_backup(dest):
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"Yedek doğrulaması başarısız, dosya silindi: {dest.name}")

    logger.info("Veritabanı yedeği alındı: %s", dest.name)
    _prune_old_backups()
    mirror_backup(dest)
    return dest


MIRROR_SETTING_KEY = "backup_mirror_dir"


def mirror_dir() -> Path | None:
    """Ayarlarda tanımlı ikinci yedek klasörü (iCloud Drive, harici disk…)."""
    try:
        from app.extensions import db
        from app.models.models import Settings

        raw = db.session.execute(
            db.select(Settings.value).where(Settings.key == MIRROR_SETTING_KEY)
        ).scalar_one_or_none()
    except Exception:
        return None
    if not raw or not raw.strip():
        return None
    return Path(raw.strip()).expanduser()


def mirror_backup(path: Path) -> Path | None:
    """Yedeği ikinci konuma kopyalar; hata ana yedeği etkilemez.

    Klasör yoksa oluşturulmaz: takılı olmayan bir harici disk yolunda
    yerel bir klasör açılıp yedekler yanlış diske yazılmasın.
    """
    import shutil

    target_dir = mirror_dir()
    if target_dir is None:
        return None
    if not target_dir.is_dir():
        logger.warning("İkinci yedek klasörü bulunamadı, kopya atlandı: %s", target_dir)
        return None
    try:
        target = target_dir / path.name
        shutil.copy2(path, target)
        if not verify_backup(target):
            target.unlink(missing_ok=True)
            logger.error("İkinci yedek kopyası doğrulanamadı: %s", target)
            return None
        files = sorted(
            (f for f in target_dir.iterdir() if _SAFE_FILENAME_RE.match(f.name)),
            key=lambda f: f.name,
            reverse=True,
        )
        for old in files[BACKUP_KEEP:]:
            old.unlink(missing_ok=True)
        logger.info("Yedek ikinci konuma kopyalandı: %s", target)
        return target
    except OSError:
        logger.exception("İkinci yedek kopyası alınamadı: %s", target_dir)
        return None


def latest_backup_time() -> datetime | None:
    files = [f for f in _backup_dir().iterdir() if _SAFE_FILENAME_RE.match(f.name)]
    if not files:
        return None
    newest = max(files, key=lambda f: f.name)
    try:
        return datetime.strptime(newest.name[len("makroortodonti_") :][:15], "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def list_backups() -> list[dict]:
    """Mevcut yedekleri yeniden eskiye sıralar."""
    backup_dir = _backup_dir()
    files = sorted(
        [f for f in backup_dir.iterdir() if _SAFE_FILENAME_RE.match(f.name)],
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    result = []
    for f in files:
        stat = f.stat()
        ts_str = f.name[len("makroortodonti_") : -len(".db")]
        try:
            ts = datetime.strptime(ts_str[:15], "%Y%m%d_%H%M%S")
            label = ts.strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            label = ts_str
        result.append(
            {
                "filename": f.name,
                "label": label,
                "size_kb": round(stat.st_size / 1024, 1),
            }
        )
    return result


def get_backup_path(filename: str) -> Path | None:
    """Güvenli dosya adı doğrulamasıyla yedek dosyasının yolunu döndürür."""
    if not _SAFE_FILENAME_RE.match(filename):
        return None
    p = _backup_dir() / filename
    return p if p.exists() else None


def _prune_old_backups() -> None:
    """BACKUP_KEEP adedinden fazla eski yedeği siler."""
    backup_dir = _backup_dir()
    files = sorted(
        [f for f in backup_dir.iterdir() if _SAFE_FILENAME_RE.match(f.name)],
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    for old in files[BACKUP_KEEP:]:
        try:
            old.unlink()
            logger.debug("Eski yedek silindi: %s", old.name)
        except OSError:
            pass


def restore_backup(backup_file: Path | str) -> Path:
    """Doğrulanmış bir yedek dosyasını aktif veritabanına güvenli şekilde geri yükler.

    WAL modundaki eski `-wal` ve `-shm` yan dosyalarını temizler ve SQLite `.backup()`
    API'sini kullanarak geri yükleme yapar.
    """
    import sqlite3

    candidate = Path(backup_file)
    if not candidate.exists() and _SAFE_FILENAME_RE.match(str(backup_file)):
        candidate = _backup_dir() / str(backup_file)
    if not candidate.exists():
        raise FileNotFoundError(f"Yedek dosyası bulunamadı: {backup_file}")

    if not verify_backup(candidate):
        raise ValueError(f"Yedek dosyası bütünlük kontrolünden geçemedi: {candidate.name}")

    target = _db_path()
    if not target:
        target = _data_dir() / "makroortodonti.db"

    try:
        from app.extensions import db

        db.session.remove()
        db.engine.dispose()
    except Exception:
        pass

    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{target}{suffix}")
        if sidecar.exists():
            try:
                sidecar.unlink()
            except OSError:
                pass

    src_conn = sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(target))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    logger.info("Veritabanı yedeği geri yüklendi: %s -> %s", candidate.name, target)
    return target


def scheduled_backup(app) -> None:
    """Scheduler tarafından her gece çağrılan görev."""
    with app.app_context():
        try:
            dest = create_backup()
            logger.info("Otomatik yedekleme tamamlandı: %s", dest.name)
        except Exception:
            logger.exception("Otomatik yedekleme başarısız")


def is_app_database(path: Path) -> bool:
    """Sağlam bir SQLite dosyası ve bu uygulamanın veritabanı mı (doktor ve sürüm tabloları)?"""
    import sqlite3

    if not verify_backup(path):
        return False
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return {"parties", "settings", "users"} <= tables


def _upgrade_schema() -> bool:
    """Geri yüklenen eski yedeğin yapısını güncel sürüme getirir; değişiklik olduysa True."""
    from flask import current_app
    from flask_migrate import upgrade
    from sqlalchemy import inspect, text

    from app.extensions import db

    def version() -> str | None:
        with db.engine.connect() as connection:
            if not inspect(connection).has_table("alembic_version"):
                return None
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()

    before = version()
    upgrade(directory=str(Path(current_app.root_path).parent / "migrations"))
    return version() != before


def restore_with_safety(source: Path) -> tuple[Path, bool]:
    """Önce mevcut veritabanının doğrulanmış yedeğini alır, sonra geri yükler ve yapıyı günceller.

    Güvenlik yedeği alınamazsa hiçbir şey değiştirilmez. Dönen yol bu güvenlik yedeğidir;
    yanlış dosya seçildiyse aynı listeden geri dönülebilir.
    """
    if not is_app_database(source):
        raise ValueError("Seçilen dosya bu uygulamanın sağlam bir veritabanı yedeği değil.")
    safety = create_backup()
    restore_backup(source)
    upgraded = _upgrade_schema()
    return safety, upgraded


def save_uploaded_backup(stream) -> Path:
    """Tarayıcıdan seçilen .db dosyasını yedek klasörüne yazar; geçersizse siler ve hata verir."""
    name = f"makroortodonti_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    target = _backup_dir() / name
    stream.save(str(target))
    if not is_app_database(target):
        target.unlink(missing_ok=True)
        raise ValueError("Seçilen dosya bu uygulamanın sağlam bir veritabanı yedeği değil.")
    return target


def browse_directories(raw: str | None) -> dict:
    """İkinci yedek klasörü seçimi için yalnız klasörleri listeler (dosya içeriği okunmaz)."""
    import os
    import string

    home = Path.home()
    try:
        current = Path(raw).expanduser().resolve() if raw else home
        if not current.is_dir():
            current = home
    except (OSError, RuntimeError, ValueError):
        current = home
    try:
        children = sorted(
            (p for p in current.iterdir() if p.is_dir() and not p.name.startswith((".", "$"))),
            key=lambda p: p.name.casefold(),
        )
    except OSError:
        children = []
    roots = [str(home)]
    if os.name == "nt":
        roots += [f"{letter}:\\" for letter in string.ascii_uppercase if Path(f"{letter}:\\").exists()]
    else:
        volumes = Path("/Volumes")
        if volumes.is_dir():
            roots += [str(p) for p in sorted(volumes.iterdir()) if p.is_dir()]
        icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
        if icloud.is_dir():
            roots.insert(1, str(icloud))
    parent = current.parent if current.parent != current else None
    return {
        "path": str(current),
        "parent": str(parent) if parent else None,
        "dirs": [{"name": p.name, "path": str(p)} for p in children[:300]],
        "roots": roots,
    }
