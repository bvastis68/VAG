"""Manage phone-app accounts and the command key.

    python3 manage.py adduser billy --role owner     # asks for the password twice
    python3 manage.py adduser kathy --role family
    python3 manage.py passwd billy
    python3 manage.py deluser kathy
    python3 manage.py list
    python3 manage.py genkey                          # prints a new TURRET_CMD_KEY for /etc/turret/secrets.env

Restart the app after changes (sudo systemctl restart turret-app) so existing sign-ins are dropped.
"""
import argparse
import getpass
import secrets
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from auth import ROLES, Users  # noqa: E402


def ask_password():
    pw = getpass.getpass("New password (10+ characters): ")
    if pw != getpass.getpass("Again: "):
        sys.exit("Passwords don't match.")
    return pw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("adduser")
    a.add_argument("name")
    a.add_argument("--role", choices=ROLES, required=True)
    sub.add_parser("passwd").add_argument("name")
    sub.add_parser("deluser").add_argument("name")
    sub.add_parser("list")
    sub.add_parser("genkey")
    args = ap.parse_args()
    if args.cmd == "genkey":
        print("TURRET_CMD_KEY=" + secrets.token_hex(32))
        return
    users = Users(yaml.safe_load(open(args.config))["users_file"])
    if args.cmd == "list":
        for n, r in users.load().items():
            print(f"{n}\t{r['role']}")
    elif args.cmd == "adduser":
        users.set(args.name, ask_password(), args.role)
        print(f"Added {args.name} ({args.role}).")
    elif args.cmd == "passwd":
        rec = users.load().get(args.name) or sys.exit("No such user.")
        users.set(args.name, ask_password(), rec["role"])
        print("Password changed.")
    elif args.cmd == "deluser":
        users.delete(args.name)
        print(f"Removed {args.name}.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as e:
        sys.exit(str(e))
