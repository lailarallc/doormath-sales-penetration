"""Create Door Math's read-only login. Run by the owner through create_reader_login.ps1.

Reuses the platform repo's backup and guard code. The owner types the password (hidden).
It goes to the server as a SCRAM verifier only, into this repo's gitignored .env, and to
Fly as a staged secret through stdin. Nothing prints it.

    --backup-only   back up, check the file reads back, show the plan, change nothing
"""

import argparse
import getpass
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
LOGIN = "doormath_sales_penetration"
ROLE = "cinderhaven_reader"
TABLES = ("raw.stores", "raw.distribution_log", "raw.scan_data", "raw.product_master")
FLY_APP = "doormath-sales-penetration"
FLY_HOST = "cinderhaven-db.flycast"
MIN_LENGTH = 20


def survey(conn, db):
    """Read-only. Returns the problems that stop the plan."""
    problems = []
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (LOGIN,))
        if cur.fetchone():
            problems.append(f"login {LOGIN} already exists; this script never changes a login")
        cur.execute(
            "SELECT rolsuper, rolcanlogin, rolcreaterole, rolcreatedb FROM pg_roles "
            "WHERE rolname = %s",
            (ROLE,),
        )
        row = cur.fetchone()
        if row is None:
            return problems + [f"role {ROLE} does not exist"]
        if any(row):
            problems.append(f"role {ROLE} has more than plain group rights")
        for table in TABLES:
            cur.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (ROLE, table))
            if not cur.fetchone()[0]:
                problems.append(f"{ROLE} cannot read {table}")
        cur.execute(
            "SELECT n.nspname || '.' || c.relname FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind IN ('r','p') AND n.nspname NOT IN ('pg_catalog','information_schema') "
            "AND has_table_privilege(%s, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')",
            (ROLE,),
        )
        writable = [r[0] for r in cur.fetchall()]
        if writable:
            problems.append(f"{ROLE} can write to: {', '.join(writable)}")
    conn.rollback()
    return problems


def print_plan(db, env_file):
    print(
        f"""
The plan (database part is one transaction):
  1. CREATE ROLE {LOGIN} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  2. ALTER ROLE {LOGIN} SET default_transaction_read_only = on
  3. GRANT CONNECT ON DATABASE {db}; GRANT {ROLE} TO {LOGIN}
  4. Write DATABASE_URL into {env_file} (gitignored)
  5. Stage DATABASE_URL on Fly app {FLY_APP} (no restart; the live site does not change)
It drops nothing and changes no table, row or other login."""
    )


def ask_password():
    while True:
        first = getpass.getpass(f"New password for {LOGIN} (hidden, {MIN_LENGTH}+ characters): ")
        if len(first) < MIN_LENGTH or not first.isascii() or not first.isprintable():
            print(f"Use {MIN_LENGTH} or more plain keyboard characters.")
        elif first != getpass.getpass("Type it again: "):
            print("The two did not match.")
        else:
            return first


def apply(conn, db, verifier):
    from psycopg2 import sql

    login, role, name = (sql.Identifier(x) for x in (LOGIN, ROLE, db))
    with conn.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '15s'")
        cur.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(login, sql.Literal(verifier))
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(login)
        )
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(name, login))
        cur.execute(sql.SQL("GRANT {} TO {}").format(role, login))
    conn.commit()


def url(host, port, db, password):
    return f"postgresql://{LOGIN}:{quote(password, safe='')}@{host}:{port}/{db}"


def place(env_file, value):
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    lines = [ln for ln in lines if ln.split("=", 1)[0].strip() != "DATABASE_URL"]
    env_file.write_text("\n".join(lines + [f"DATABASE_URL={value}"]) + "\n", encoding="utf-8")


def verify(dsn):
    """Log in as the new login: reads every table, writes to none."""
    import psycopg2

    with psycopg2.connect(dsn, connect_timeout=15) as conn, conn.cursor() as cur:
        cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        ok = not cur.fetchone()[0]
        for table in TABLES:
            cur.execute(f"SELECT EXISTS (SELECT 1 FROM {table})")
            ok = ok and cur.fetchone()[0]
            cur.execute(
                "SELECT has_table_privilege(%s, 'INSERT, UPDATE, DELETE, TRUNCATE')", (table,)
            )
            ok = ok and not cur.fetchone()[0]
    return ok


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--platform", type=Path, required=True, help="platform repo folder")
    p.add_argument("--port", type=int, default=15434)
    p.add_argument("--backup-only", action="store_true")
    args = p.parse_args()
    sys.path.insert(0, str(args.platform / "scripts"))
    import prod_guard
    import psycopg2
    from apply_truth_roles import scram_verifier
    from rotate_and_place import admin_creds, backup

    env_file = ROOT / ".env"
    if subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT).returncode:
        print("STOP: .env is not gitignored. Nothing changed.")
        return 1

    creds = admin_creds(args.platform / ".env")
    admin = {
        "host": "localhost", "port": args.port, "dbname": creds["db"],
        "user": creds["user"], "password": creds["password"], "connect_timeout": 15,
    }
    prod_guard.check(host="localhost", port=args.port)

    def current_problems():
        conn = psycopg2.connect(**admin)
        try:
            return survey(conn, creds["db"])
        finally:
            conn.close()

    problems = current_problems()
    if problems:
        print("STOP, nothing changed:\n  " + "\n  ".join(problems))
        return 1
    out = args.platform / f"backup-prod-{datetime.now():%Y%m%d-%H%M%S-%f}.dump"
    print(f"Backing up to {out.name} (a few minutes) ...", flush=True)
    ok, detail = backup(creds, args.port, out, ["docker"])
    print(f"Backup: {detail}")
    if not ok:
        print("STOP: no good backup. Nothing changed.")
        return 1
    print_plan(creds["db"], env_file)
    if args.backup_only:
        print("\nBackup only: nothing changed.")
        return 0
    if input("\nType CREATE to do this: ").strip() != "CREATE":
        print("Not confirmed. Nothing changed.")
        return 1
    password = ask_password()
    if current_problems():
        print("STOP: the database changed since the plan. Nothing changed; run again.")
        return 1
    conn = psycopg2.connect(**admin)
    try:
        apply(conn, creds["db"], scram_verifier(password))
    except Exception as e:  # noqa: BLE001 - every failure rolls back
        print(f"FAILED, rolled back, nothing changed ({type(e).__name__}).")
        return 1
    finally:
        conn.close()
    print("Login created.")
    local = url("localhost", args.port, creds["db"], password)
    place(env_file, local)
    passed = verify(local)
    print(f"{'PASS' if passed else 'FAIL'}  read-only login: reads all four tables, writes none")
    if not passed:
        return 1
    secret = f"DATABASE_URL={url(FLY_HOST, 5432, creds['db'], password)}\n"
    r = subprocess.run(
        ["flyctl", "secrets", "import", "--stage", "-a", FLY_APP],
        input=secret, text=True, capture_output=True,
    )
    print(f"{'PASS' if r.returncode == 0 else 'FAIL'}  Fly secret staged (not live yet)")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
