"""Command-line interface commands for Makro Ortodonti."""

import click
from flask.cli import AppGroup

db_cli = AppGroup("db-tools", help="Database management and seeding commands.")


@db_cli.command("seed")
def seed_db_command():
    """Seed the database with initial catalog, exchange rates, and admin user."""
    from app.models.database import init_db, seed_sample_data

    click.echo("Initializing database tables...")
    init_db()
    click.echo("Seeding catalog and sample data...")
    generated_password = seed_sample_data()
    if generated_password:
        click.echo("=" * 60)
        click.echo(f"  Admin şifresi (bir daha gösterilmeyecek): {generated_password}")
        click.echo("=" * 60)
    click.echo("Database seeding completed successfully.")


@db_cli.command("reset-password")
@click.option("--username", default="admin", help="Kullanıcı adı (varsayılan: admin)")
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True, help="Yeni şifre")
def reset_password_command(username, password):
    """Reset the password for a user (defaults to admin)."""
    from app.extensions import db
    from app.models.models import User
    import bcrypt

    user = db.session.execute(db.select(User).where(User.username == username)).scalar_one_or_none()

    if not user:
        click.echo(f"Hata: '{username}' adında bir kullanıcı bulunamadı.", err=True)
        return

    user.password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    db.session.commit()
    click.echo(f"Başarılı: '{username}' kullanıcısının şifresi güncellendi.")


@db_cli.command("create-user")
@click.option("--username", prompt="Kullanıcı adı", help="Yeni kullanıcının kullanıcı adı")
@click.option("--full-name", default="", help="Kullanıcının tam adı")
@click.option(
    "--role",
    type=click.Choice(["admin", "staff"], case_sensitive=False),
    default="staff",
    help="Kullanıcı rolü (admin veya staff)",
)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True, help="Kullanıcı şifresi")
def create_user_command(username, full_name, role, password):
    """Yeni bir kullanıcı (admin veya staff) oluşturur."""
    import bcrypt
    from app.extensions import db
    from app.models.models import User

    username = username.strip()
    if not username:
        click.echo("Hata: Kullanıcı adı boş olamaz.", err=True)
        raise SystemExit(1)

    existing = db.session.execute(db.select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        click.echo(f"Hata: '{username}' adında bir kullanıcı zaten mevcut.", err=True)
        raise SystemExit(1)

    pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    user = User(
        username=username,
        full_name=(full_name or username).strip(),
        password_hash=pw_hash,
        role=role.lower(),
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    click.echo(f"Başarılı: '{username}' ({user.role}) kullanıcısı oluşturuldu.")


@db_cli.command("backup")
def backup_command():
    """Veritabanının doğrulanmış bir yedeğini data/backups/ altına alır.

    Uygulama süreci çalışmıyorken de (ör. cron) kullanılabilir:
        flask --app run:app db-tools backup
    """
    from app.services.backup_service import create_backup

    try:
        dest = create_backup()
    except Exception as exc:
        click.echo(f"Hata: yedek alınamadı: {exc}", err=True)
        raise SystemExit(1) from exc
    click.echo(f"Yedek alındı ve doğrulandı: {dest}")


@db_cli.command("restore")
@click.argument("backup_file")
def restore_command(backup_file):
    """Belirtilen yedek dosyasını doğrular ve güvenli şekilde geri yükler."""
    from app.services.backup_service import restore_backup

    try:
        target = restore_backup(backup_file)
    except Exception as exc:
        click.echo(f"Hata: yedek geri yüklenemedi: {exc}", err=True)
        raise SystemExit(1) from exc
    click.echo(f"Yedek başarıyla geri yüklendi: {target}")


def register_cli_commands(app):
    """Register custom CLI commands with the Flask application."""
    app.cli.add_command(db_cli)
