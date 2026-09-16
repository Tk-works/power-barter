"""
Account provisioning CLI (F1).

    python -m backend.scripts.create_user --username tk --household "House 1"
    python -m backend.scripts.create_user --username admin --household "Admin" --manager
    python -m backend.scripts.create_user --demo

Why a script rather than a registration endpoint: this community is
permissioned (docs/FRONTEND_ARCHITECTURE.md 4.2) - admission is a decision the
community makes, not something a visitor does to themselves. A public
self-registration route would contradict that model, and would also be the
single most attackable endpoint in the system. Member-initiated join requests
with manager approval are F10/F11; until then, accounts are provisioned by
someone with shell access to the host.

Passwords are never accepted as a command-line argument. They would land in
shell history, in the process table, and in any terminal recording. The script
prompts instead, or generates one and prints it once.
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import sys

from backend.app.auth.password import PREFERRED, hash_password
from backend.app.config import Settings
from backend.app.models import accounts, db

# Matches the three replay nodes in backend/app/ingest/replay.py, so a demo
# database lines up with the synthetic data the backend is already producing.
DEMO_HOUSEHOLDS = [
    ("Household A", 1),
    ("Household B", 2),
    ("Household C", 3),
]

GENERATED_PASSWORD_BYTES = 12


def _connect(db_path: str):
    conn = db.get_connection(db_path)
    db.init_db(conn)
    return conn


def _ensure_household(conn, name: str) -> int:
    for row in accounts.list_households(conn):
        if row["name"] == name:
            return row["household_id"]
    return accounts.create_household(conn, name)


def _prompt_password() -> str:
    first = getpass.getpass("Password: ")
    if len(first) < 12:
        sys.exit("Password must be at least 12 characters "
                 "(length beats composition rules - NIST SP 800-63B).")
    if first != getpass.getpass("Confirm password: "):
        sys.exit("Passwords did not match.")
    return first


def create_one(conn, username: str, household: str, manager: bool,
                password: str | None) -> str:
    if accounts.get_user_by_username(conn, username):
        sys.exit(f"User {username!r} already exists.")

    household_id = _ensure_household(conn, household)
    generated = password is None
    password = password or secrets.token_urlsafe(GENERATED_PASSWORD_BYTES)

    accounts.create_user(
        conn,
        username=username,
        password_hash=hash_password(password),
        household_id=household_id,
        role=db.ROLE_MANAGER if manager else db.ROLE_MEMBER,
    )
    role = "manager" if manager else "member"
    print(f"Created {role} {username!r} in household {household!r} "
          f"(hash: {PREFERRED})")
    if generated:
        print(f"  generated password: {password}")
        print("  Shown once. It is not recoverable - only its hash is stored.")
    return password


def seed_demo(conn) -> None:
    """
    One manager plus three member households bound to replay nodes 1/2/3.

    Passwords are randomly generated and printed once, never hardcoded.
    Checked-in default credentials are a genuine finding an examiner can point
    at, and they have a way of surviving into deployments.
    """
    print("Seeding demo accounts (passwords generated, shown once):\n")
    create_one(conn, "manager", "Community Management", manager=True, password=None)
    for name, node_id in DEMO_HOUSEHOLDS:
        username = name.split()[-1].lower()  # household a -> "a"
        create_one(conn, f"member{username}", name, manager=False, password=None)
        household_id = _ensure_household(conn, name)
        # Only the ownership fact is recorded. No row is written to `nodes`,
        # because that table means "heard on air" - replay (or a real node)
        # creates it on first frame, with a timestamp something actually
        # observed rather than one invented here.
        accounts.bind_node(conn, node_id, household_id)
        print(f"  bound node {node_id} -> {name}\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create Power Barter accounts")
    parser.add_argument("--username")
    parser.add_argument("--household")
    parser.add_argument("--manager", action="store_true",
                        help="grant the manager role (default: member)")
    parser.add_argument("--node", type=int, action="append", default=[],
                        help="bind this node id to the household (repeatable)")
    parser.add_argument("--generate-password", action="store_true",
                        help="generate and print a password instead of prompting")
    parser.add_argument("--demo", action="store_true",
                        help="seed one manager and three demo households "
                             "bound to replay nodes 1/2/3")
    parser.add_argument("--db", help="database path (default: from environment)")
    args = parser.parse_args(argv)

    db_path = args.db or Settings.from_env().db_path
    conn = _connect(db_path)
    print(f"Database: {db_path} (schema v{db.schema_version(conn)})\n")

    if args.demo:
        seed_demo(conn)
        return

    if not args.username or not args.household:
        parser.error("--username and --household are required unless --demo is used")

    password = None if args.generate_password else _prompt_password()
    create_one(conn, args.username, args.household, args.manager, password)

    if args.node:
        household_id = _ensure_household(conn, args.household)
        for node_id in args.node:
            accounts.bind_node(conn, node_id, household_id)
            print(f"  bound node {node_id} -> {args.household}")


if __name__ == "__main__":
    main()
