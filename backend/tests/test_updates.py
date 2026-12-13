import json
from pathlib import Path
from subprocess import CalledProcessError

import pytest
from test_phase1_api import account
from test_phase1_api import api as api
from test_phase1_api import owned as owned

from app.core.config import settings


async def test_permissions_confirm_and_maintenance(owned, monkeypatch, tmp_path):
    client, headers, project, _, _ = owned
    url = "/api/studio/updates"
    user_id = (await client.get("/api/auth/me", headers=headers)).json()["id"]
    other = await account(client, "other-admin-check@example.test")
    assert (await client.get(url)).status_code == 401
    assert not (await client.get(url, headers=headers)).json()["enabled"]
    assert (await client.post(url, headers=headers, json={"version": "v0.4.0"})).status_code == 403

    state, inbox = tmp_path / "status.json", tmp_path / "inbox"
    inbox.mkdir()
    monkeypatch.setattr(settings, "update_inbox", inbox)
    monkeypatch.setattr(settings, "update_status_path", state)
    monkeypatch.setattr(settings, "update_admin_user_id", user_id)
    state.write_text(json.dumps({"current": "v0.3.0", "available": "v0.4.0", "phase": "idle"}))
    assert not (await client.get(url, headers=other)).json()["enabled"]
    assert (await client.get(url, headers=headers)).json()["available"] == "v0.4.0"
    assert (await client.post(url, headers=other, json={"version": "v0.4.0"})).status_code == 403
    for invalid in (
        {"version": "0.4.0"},
        {"version": "../v0.4.0"},
        {"version": "v0.4.0", "cmd": "no"},
    ):
        assert (await client.post(url, headers=headers, json=invalid)).status_code == 422
    assert (await client.post(url, headers=headers, json={"version": "v0.3.0"})).status_code == 409
    assert (await client.post(url, headers=headers, json={"version": "v0.4.0"})).status_code == 202
    assert json.loads((inbox / "request.json").read_text()) == {"version": "v0.4.0"}
    assert (await client.post(url, headers=headers, json={"version": "v0.4.0"})).status_code == 409
    state.write_text(json.dumps({"current": "v0.3.0", "phase": "installing"}))
    assert (await client.get(f"/api/projects/{project}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/projects/{project}", headers=headers)).status_code == 503


@pytest.fixture
def host():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "comic_host_updater", Path(__file__).resolve().parents[2] / "deploy/updater/update.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release(tag):
    return dict(version=tag, backend="sha256:" + "a" * 64, frontend="sha256:" + "b" * 64)


def test_host_applies_only_trusted_pending_release_and_recovers(host, monkeypatch, tmp_path):
    u = host.Updater(tmp_path, tmp_path, "deploy")
    old, new = release("v0.3.0"), release("v0.4.0")
    host.atomic(u.installed, old)
    monkeypatch.setattr(host, "latest_tag", lambda: new["version"])
    monkeypatch.setattr(host, "manifest", lambda _: new)
    steps = []
    monkeypatch.setattr(u, "pull", lambda rel: steps.append(("pull", rel["version"])))
    monkeypatch.setattr(u, "compose", lambda _, *args: steps.append(args))
    monkeypatch.setattr(u, "drain_jobs", lambda _: steps.append(("drain",)))

    def backup(_, path):
        steps.append(("backup",))
        path.write_bytes(b"test")

    def start(rel):
        steps.append(("start", rel["version"]))
        if rel == new:
            raise CalledProcessError(1, ["healthcheck"])

    monkeypatch.setattr(u, "backup", backup)
    monkeypatch.setattr(u, "start", start)
    monkeypatch.setattr(u, "restore", lambda _, path: steps.append(("restore", path.read_bytes())))
    u.tick()
    assert host.read(u.status)["available"] == new["version"]
    assert not steps  # A released version never installs without an explicit request.
    pending = u.inbox / "request.json"
    pending.symlink_to(u.installed)
    with pytest.raises(OSError):
        u.tick()
    assert not pending.is_symlink() and not steps
    host.atomic(pending, {"version": "v9.9.9"})
    with pytest.raises(ValueError):
        u.tick()
    assert not steps
    host.atomic(pending, {"version": new["version"]})
    with pytest.raises(CalledProcessError):
        u.tick()
    assert steps == [
        ("pull", "v0.4.0"),
        ("drain",),
        ("stop", "backend"),
        ("drain",),
        ("stop", "worker"),
        ("backup",),
        ("start", "v0.4.0"),
        ("stop", "frontend", "backend", "worker"),
        ("restore", b"test"),
        ("start", "v0.3.0"),
    ]
    assert host.read(u.installed) == old and host.read(u.status)["phase"] == "failed"
    assert not u.journal.exists()
    monkeypatch.setattr(u, "start", lambda _: None)
    host.atomic(pending, {"version": new["version"]})
    u.tick()
    assert host.read(u.installed) == new and host.read(u.status)["phase"] == "done"


def test_backup_restore_runs_against_real_sqlite(host, tmp_path):
    import sqlite3
    import subprocess
    import sys

    db = tmp_path / "studio.db"
    with sqlite3.connect(db) as c:
        c.executescript("CREATE TABLE gen(id integer); INSERT INTO gen VALUES (42);")
    helper = host.COPY_DB.replace("/app/data/comic-studio.db", str(db))
    backup = subprocess.check_output([sys.executable, "-c", helper, "backup"])
    with sqlite3.connect(db) as c:
        c.execute("DELETE FROM gen")
    subprocess.run([sys.executable, "-c", helper, "restore"], input=backup, check=True)
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT id FROM gen").fetchone() == (42,)
