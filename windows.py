"""Entorno local Windows con PostgreSQL 16 y Python 3.12."""
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg

root = Path(__file__).resolve().parent
home = root.parent / "Telefonia-Entorno"
binario = home / "pgsql" / "bin"
private = home / "privado"
data = private / "datos"
password = private / "postgres.key"
appkey = private / "api.key"


def pg(tool, *args, check=True):
    return subprocess.run([binario / (tool + ".exe"), *args], check=check)


def prepare():
    if not private.exists():
        private.mkdir()
        sid = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"],
                                      text=True).strip().split('","')[-1].strip('"')
        subprocess.run(["icacls", private, "/inheritance:r", "/grant:r",
                        f"*{sid}:(OI)(CI)F"], check=True)
        for path in (password, appkey):
            with path.open("x", encoding="ascii") as out:
                out.write(secrets.token_hex(32))
    if not (data / "PG_VERSION").exists():
        pg("initdb", "-D", data, "-U", "postgres", "--encoding=UTF8",
           "--locale=C", "--auth=scram-sha-256", f"--pwfile={password}")
    status = pg("pg_ctl", "-D", data, "status", check=False)
    if status.returncode == 3:
        pg("pg_ctl", "-D", data, "-l", private / "postgres.log",
           "-o", "-h 127.0.0.1 -p 55432", "-w", "start")
    else:
        status.check_returncode()
    os.environ.update(PGHOST="127.0.0.1", PGPORT="55432", PGUSER="telefonia",
                      PGDATABASE="telefonia", PGPASSWORD=appkey.read_text())
    with psycopg.connect(user="postgres", dbname="postgres", autocommit=True,
                         password=password.read_text()) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='telefonia'").fetchone():
            from psycopg import sql
            db.execute(sql.SQL("CREATE ROLE telefonia LOGIN PASSWORD {}").format(
                sql.Literal(os.environ["PGPASSWORD"])))
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='telefonia'").fetchone():
            db.execute("CREATE DATABASE telefonia OWNER telefonia")


if __name__ == "__main__":
    commands = {"api": ["uvicorn", "app.main:app", "--host", "127.0.0.1",
                        "--port", "8000", "--no-proxy-headers"],
                "admin": ["app.inicializar"], "base": []}
    mode = sys.argv[1] if len(sys.argv) > 1 else "api"
    if mode not in commands:
        sys.exit("Uso: windows.py [api|admin|base]")
    prepare()
    if mode == "api":
        os.environ.setdefault("UBA_ACCESO_LOCAL", "1")
    if commands[mode]:
        sys.exit(subprocess.call([sys.executable, "-m", *commands[mode]], cwd=root / "backend"))
