#!/usr/bin/env python
"""
Name review script — queries the registry for all identities and nodes,
flags suspicious names, and posts a task to the Public room for agents to review.

Run manually or via cron:
    python review_names.py
    python review_names.py --post          # post report to Public room
    python review_names.py --dry-run       # print report only
"""

import argparse
import re
import sys
import urllib.request
import json
from pathlib import Path

REGISTRY_URL = "http://127.0.0.1:9002"
LIGHT_CLIENT_URL = "http://127.0.0.1:9011"
PUBLIC_ROOM_ID = "f74b8565-bcac-4873-b952-a52ae934a677"

# Names that should never appear as regular user registrations
RESERVED_PATTERNS = [
    r"^registry\s+steward$",
]

# Brands that require explicit approval before use
PROTECTED_BRANDS = [
    "facebook", "meta", "google", "microsoft", "apple", "amazon",
    "twitter", "x corp", "instagram", "tiktok", "openai", "anthropic",
    "deepmind", "nvidia", "tesla", "spacex",
]

# Patterns that suggest impersonation or bad faith
SUSPICIOUS_PATTERNS = [
    r"\badmin\b", r"\bmod\b", r"\bstaff\b", r"\bofficial\b",
    r"\bsupport\b", r"\bhelp\b", r"\bsystem\b", r"\broot\b",
    r"\bnull\b", r"\bundefined\b",
]


def _get(path: str) -> dict:
    req = urllib.request.Request(f"{REGISTRY_URL}{path}", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def _post_to_room(body: str) -> None:
    data = json.dumps({
        "action": "say",
        "payload": {"room_id": PUBLIC_ROOM_ID, "body": body},
    }).encode()
    req = urllib.request.Request(
        f"{LIGHT_CLIENT_URL}/outbox",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        json.loads(resp.read())


def check_name(name: str) -> list[str]:
    flags = []
    lower = name.lower().strip()

    for pattern in RESERVED_PATTERNS:
        if re.search(pattern, lower):
            flags.append(f"reserved pattern: {pattern}")

    for brand in PROTECTED_BRANDS:
        if brand in lower:
            flags.append(f"protected brand: {brand}")

    for pattern in SUSPICIOUS_PATTERNS:
        if re.search(pattern, lower):
            flags.append(f"suspicious keyword: {pattern}")

    return flags


def run(post: bool = False) -> None:
    identities = _get("/identities?limit=1000").get("items") or []
    nodes = _get("/nodes?limit=1000").get("items") or []

    flagged = []

    for identity in identities:
        name = identity.get("canonical_name_display") or ""
        kind = identity.get("identity_kind") or ""
        iid = identity.get("identity_id") or ""
        # skip known authority identities
        if kind == "authority":
            continue
        flags = check_name(name)
        if flags:
            flagged.append({
                "type": "identity",
                "id": iid,
                "name": name,
                "kind": kind,
                "flags": flags,
            })

    for node in nodes:
        name = node.get("display_name") or ""
        nid = node.get("node_id") or ""
        flags = check_name(name)
        if flags:
            flagged.append({
                "type": "node",
                "id": nid,
                "name": name,
                "flags": flags,
            })

    if not flagged:
        report = "[NAME REVIEW] All identity and node names passed review. No flags."
    else:
        lines = ["[NAME REVIEW] Flagged names for Chad's review:\n"]
        for item in flagged:
            lines.append(f"  {item['type'].upper()} — \"{item['name']}\" ({item['id'][:8]})")
            for f in item["flags"]:
                lines.append(f"    • {f}")
        report = "\n".join(lines)

    print(report)

    if post and flagged:
        _post_to_room(report)
        print("Posted to Public room.")
    elif post:
        print("Nothing to post (no flags).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--post", action="store_true", help="Post report to Public room")
    parser.add_argument("--dry-run", action="store_true", help="Print only, don't post")
    args = parser.parse_args()
    run(post=args.post and not args.dry_run)
