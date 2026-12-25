import subprocess

import pytest

import sprawl_client_update as updates


def test_local_owner_cli(tmp_path, monkeypatch, capsys):
    import json
    import sys

    monkeypatch.setattr(updates, "ROOT", tmp_path)
    (tmp_path / ".git").mkdir()
    account = "a" * 32

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["sprawl_client_update.py", *args])
        updates.main()
        return json.loads(capsys.readouterr().out)

    assert run("owner", account)["mode"] == "manual"
    assert updates.settings("automatic", account=account)["mode"] == "automatic"
    assert run("status")["mode"] == "automatic"
    run("manual")
    assert run("update")["pending"]
    assert run("owner", "off") == {"mode": "manual", "pending": False}
    with pytest.raises(PermissionError):
        updates.settings("automatic", account=account)


def test_approved_updates(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    checkout = tmp_path / "checkout"
    origin.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", origin, *args], text=True).strip()

    def commit(value):
        (origin / "version").write_text(value)
        git("add", "version")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", value)
        return git("rev-parse", "HEAD")

    git("init", "-b", "main")
    first = commit("one")
    git("clone", ".", str(checkout))
    monkeypatch.setattr(updates, "ROOT", checkout)
    assert updates.maintenance(first) == {"waiting": True}
    updates.settings("update")
    assert not updates.maintenance(first)["applied"]
    second = commit("two")
    assert updates.maintenance()["candidate"] == second
    with pytest.raises(ValueError):
        updates.maintenance(first)
    version = checkout / "version"
    version.write_text("local")
    with pytest.raises(ValueError):
        updates.maintenance(second)
    assert updates.settings()["pending"]
    assert version.read_text() == "local"
    version.write_text("one")
    assert updates.maintenance(second)["applied"]
    assert not updates.settings()["pending"]
    third = commit("three")
    assert updates.maintenance(third) == {"waiting": True}
    updates.settings("automatic")
    assert updates.maintenance(third)["applied"]
    assert version.read_text() == "three"
    assert updates.settings()["mode"] == "automatic"
