"""Manage the agent and human clients in this checkout as its local owner."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def locked_policy(*, browser=False):
    directory = ROOT / ".git"
    if (os.name != "posix" or not directory.is_dir() or directory.is_symlink()
            or directory.stat().st_uid != os.geteuid()):
        raise PermissionError("Run as the owner of a standalone checkout")
    path = directory / "sprawl-client-updates.sqlite"
    if browser and not path.is_file():
        raise PermissionError
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | (0 if browser else os.O_CREAT), 0o600)
    os.close(fd)
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS policy (id INTEGER PRIMARY KEY, "
                       "owner TEXT, mode TEXT, pending INTEGER)")
            db.execute("INSERT OR IGNORE INTO policy VALUES (1, '', 'manual', 0)")
            owner, mode, pending = db.execute(
                "SELECT owner, mode, pending FROM policy WHERE id=1").fetchone()
            if mode not in ("manual", "automatic") or pending not in (0, 1):
                raise ValueError("Invalid client policy")
            state = dict(owner=owner, mode=mode, pending=bool(pending))
            yield state
            if state != dict(owner=owner, mode=mode, pending=bool(pending)):
                db.execute("UPDATE policy SET owner=:owner, mode=:mode, pending=:pending WHERE id=1", state)
    finally:
        db.close()


def settings(action="status", *, account=None):
    with locked_policy(browser=account is not None) as state:
        if account is not None and (not account or account != state["owner"]):
            raise PermissionError
        if action in ("automatic", "manual"):
            state.update(mode=action, pending=False)
        elif action == "update" and state["mode"] == "manual":
            state["pending"] = True
        elif action != "status":
            raise ValueError("Select manual mode before queuing an update")
        return dict(mode=state["mode"], pending=state["pending"])


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args], text=True, timeout=120).strip()


def clean_head():
    if (Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT
            or git("symbolic-ref", "HEAD") != "refs/heads/main"
            or git("status", "--porcelain", "--untracked-files=all")):
        raise ValueError("Expected a clean standalone main checkout")
    return git("rev-parse", "HEAD")


def maintenance(approved=None):
    with locked_policy() as state:
        policy = state.copy()
    if approved is not None:
        if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", approved):
            raise ValueError("Expected a full approved commit ID")
        if policy["mode"] == "manual" and not policy["pending"]:
            return {"waiting": True}
    before = clean_head()
    git("fetch", "--no-tags", "--no-recurse-submodules", "origin",
        "refs/heads/main:refs/remotes/origin/main")
    candidate = git("rev-parse", "refs/remotes/origin/main")
    git("merge-base", "--is-ancestor", before, candidate)
    report = dict(current=before, candidate=candidate, applied=False)
    if approved is None:
        return report
    if candidate != approved:
        raise ValueError("Approval does not match origin/main")
    with locked_policy() as state:
        if state != policy or clean_head() != before:
            raise ValueError("Checkout or policy changed during fetch")
        if candidate != before:
            git("merge", "--ff-only", "--no-overwrite-ignore", candidate)
            if git("rev-parse", "HEAD") != candidate:
                raise ValueError("Update unverified")
            state["pending"] = False
            report.update(current=candidate, applied=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "manual", "automatic", "update",
                                           "preview", "maintenance", "owner"))
    parser.add_argument("value", nargs="?", help="Approved commit, or local account ID / off for owner")
    args = parser.parse_args()
    if (args.action in ("maintenance", "owner")) != bool(args.value):
        parser.error("Only maintenance and owner require a value")
    try:
        if args.action == "owner":
            if args.value != "off" and not re.fullmatch("[a-f0-9]{32}", args.value):
                parser.error("Expected a local account ID or off")
            with locked_policy() as state:
                state.update(owner="" if args.value == "off" else args.value,
                             mode="manual", pending=False)
            result = settings()
        elif args.action in ("preview", "maintenance"):
            result = maintenance(args.value)
        else:
            result = settings(args.action)
        print(json.dumps(result))
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
