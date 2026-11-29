"""Run CODShield with one command: the web server and the event worker together.

    python run.py            # uses DATABASE_URL from .env (Supabase or any PostgreSQL)
    python run.py --demo     # throwaway local database (PGlite) with a seeded demo shop;
                             # nothing touches Supabase, Gemini is off unless --ai is given

Options: --port 8000, --host 127.0.0.1, --no-worker, --ai (with --demo).
"""
import argparse
import os
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_demo_database():
    """Start PGlite, build the schema and seed the demo shop. Returns the server process."""
    if not (ROOT / "tools" / "pglite" / "node_modules").is_dir():
        sys.exit("Demo database needs Node.js packages: run `npm ci` in tools/pglite first.")
    port = _free_port()
    proc = subprocess.Popen(["node", str(ROOT / "tools" / "pglite" / "server.mjs")],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=dict(os.environ, PGLITE_PORT=str(port)), text=True)
    if "PGLITE_READY" not in (proc.stdout.readline() or ""):
        sys.exit("The local demo database did not start.")
    os.environ.update({
        "DATABASE_URL": f"postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable",
        "DB_SINGLE_CONNECTION": "1",
    })
    # Demo-only secrets, generated fresh each run, never written anywhere.
    if not os.getenv("HASH_SALT") or os.getenv("CODSHIELD_DEMO_FRESH_SECRETS", "1") == "1":
        os.environ["HASH_SALT"] = secrets.token_urlsafe(24)
        from cryptography.fernet import Fernet
        os.environ["PHONE_ENC_KEY"] = Fernet.generate_key().decode()
    import db
    from seed import DEMO_PHONE, DEMO_PIN, DEMO_SLUG, seed_demo
    conn = db.connect()
    try:
        cur = conn.cursor()
        cur.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
        cur.execute("create table schema_migrations (filename text primary key, applied_at timestamptz not null default now())")
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            cur.execute(path.read_text(encoding="utf-8"))
            cur.execute("insert into schema_migrations (filename) values (%s)", (path.name,))
        seed_demo(cur)
        conn.commit()
    finally:
        conn.close()
    print(f"Demo database ready. Demo shop: /s/{DEMO_SLUG}  seller sign-in: {DEMO_PHONE} / PIN {DEMO_PIN}")
    return proc


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--ai", action="store_true", help="with --demo, keep Gemini on if a key is set")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--no-worker", action="store_true")
    args = parser.parse_args()

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    demo_db = None
    if args.demo:
        if not args.ai:
            os.environ["AI_PROVIDER"] = "fake"
        os.environ.setdefault("PUBLIC_BASE_URL", f"http://{args.host}:{args.port}")
        # Demo: every integration in fake mode, with quick courier polls so tracking moves.
        for key, value in {"BILL_PAYMENTS": "on", "BILL_PAY_TO": "Easypaisa 0300 0000000 (CODShield demo, not real)",
                           "JAZZCASH_MODE": "fake", "SAFEPAY_MODE": "fake", "SMS_MODE": "fake", "SHEETS_MODE": "fake",
                           "COURIER_FIRST_POLL_MINUTES": "1", "COURIER_POLL_MINUTES": "1", "WORKER_TICK_SECONDS": "15"}.items():
            os.environ.setdefault(key, value)
        demo_db = start_demo_database()

    import config
    try:
        config.check_startup()
    except config.ConfigError as exc:
        sys.exit(str(exc))

    if not args.demo and config.public_base_url().startswith("http://127.0.0.1"):
        print("Warning: PUBLIC_BASE_URL is not set, so shop and confirmation links point at "
              "127.0.0.1. Set it to this site's public address.")

    stop = threading.Event()
    if not args.no_worker:
        import worker
        threading.Thread(target=worker.main, kwargs={"stop": stop}, daemon=True, name="worker").start()
        print("Event worker started.")

    import uvicorn
    import web_gateway
    print(f"CODShield on http://{args.host}:{args.port}  (seller app: /app, admin: /admin)")
    try:
        uvicorn.run(web_gateway.app, host=args.host, port=args.port, log_level="warning",
                    proxy_headers=True, forwarded_allow_ips="*")
    finally:
        stop.set()
        if demo_db is not None:
            try:
                demo_db.stdin.close()
                demo_db.wait(timeout=10)
            except Exception:
                demo_db.kill()


if __name__ == "__main__":
    main()
