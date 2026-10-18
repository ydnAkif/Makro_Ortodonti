"""Tek süreçli Windows/macOS/Linux WSGI sunucusu; yeniden yükleyici kullanmaz."""

import os

from app import create_app


def main():
    from waitress import serve

    app = create_app()
    serve(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5001")), threads=4)


if __name__ == "__main__":
    main()
