"""Management commands.

  python manage.py run [--port 8000]         development server (Flask, threaded)
  python manage.py serve [--port 8000]       production server (waitress)
  python manage.py migrate                   apply database migrations
  python manage.py seed-demo                 create synthetic demo accounts (refused in production)
  python manage.py reset-demo                remove and recreate ONLY the synthetic demo accounts
  python manage.py reindex                   rebuild the vector index from published documents
  python manage.py backup                    consistent online backup of the database + vector index
  python manage.py restore <backup.db>       restore a backup (server must be stopped)
  python manage.py expire                    run subscription expiry lifecycle
"""
import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import config  # noqa: E402
from app.db import connect, migrate  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()

    if a.command in ("run", "serve"):
        from app import create_app

        app = create_app()
        if a.command == "run":
            app.run(host=a.host, port=a.port, threaded=True, debug=False)
        else:
            from waitress import serve

            print(f"Serving on http://{a.host}:{a.port} (waitress)")
            serve(app, host=a.host, port=a.port, threads=12)
        return
    conn = connect()
    if a.command == "migrate":
        print("Applied:", migrate(conn) or "nothing (up to date)")
    elif a.command in ("seed-demo", "reset-demo"):
        migrate(conn)
        from app.seed import DEMO_PASSWORDS, seed_demo, seed_reference_data

        seed_reference_data(conn)
        print(seed_demo(conn, reset=a.command == "reset-demo"))
        print("Demo passwords:", DEMO_PASSWORDS)
    elif a.command == "reindex":
        from app.services.vector_store import knowledge_index

        knowledge_index.rebuild(conn)
        print(knowledge_index.status())
    elif a.command == "backup":
        out_dir = Path(config.BACKUP_DIR)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = out_dir / f"voice_agent-{stamp}.db"
        dest = sqlite3.connect(target)
        conn.backup(dest)  # consistent online snapshot
        dest.close()
        vec = Path(config.VECTOR_DIR)
        if vec.exists():
            shutil.copytree(vec, out_dir / f"vectors-{stamp}")
        print("Backup written:", target)
    elif a.command == "restore":
        if not a.arg or not Path(a.arg).exists():
            sys.exit("Usage: manage.py restore <backup.db>")
        conn.close()
        src = sqlite3.connect(a.arg)
        ok = src.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            sys.exit(f"Backup failed integrity check: {ok}")
        dest = sqlite3.connect(config.DATABASE_PATH)
        src.backup(dest)
        dest.close()
        src.close()
        print("Restored", a.arg, "-> run 'manage.py reindex' if documents changed")
    elif a.command == "expire":
        from app.services.accounts import expire_due

        print("Expired:", expire_due(conn))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
