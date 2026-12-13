#!/usr/bin/env python3
"""Host-only installer. The web app can request a version, never a command."""

import argparse
import fcntl
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO = "ChicaChan/comic-studio"
REGISTRY = "ghcr.io/chicachan/comic-studio-"
ROOT = Path("/var/lib/comic-studio-updater")
TAG = re.compile(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
DB = "/app/data/comic-studio.db"
INTERVAL = 900
JOBS = f"""
import sqlite3
db=sqlite3.connect('file:{DB}?mode=ro',uri=True)
query="SELECT count(*) FROM generation_job WHERE status IN ('queued','running')"
print(db.execute(query).fetchone()[0])
""".strip()
COPY_DB = """
import os,sqlite3,sys,tempfile
from pathlib import Path
target=Path('/app/data/comic-studio.db')
fd,path=tempfile.mkstemp(prefix='comic-update-',suffix='.db')
os.close(fd)
try:
    if sys.argv[1]=='backup':
        src=sqlite3.connect(f'file:{target}?mode=ro',uri=True)
        dst=sqlite3.connect(path)
        try: src.backup(dst)
        finally: dst.close(); src.close()
        with open(path,'rb') as f:
            while block:=f.read(1024*1024): sys.stdout.buffer.write(block)
    else:
        with open(path,'wb') as f:
            while block:=sys.stdin.buffer.read(1024*1024): f.write(block)
        src=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
        dst=sqlite3.connect(target)
        try:
            if src.execute('PRAGMA quick_check').fetchone()!=('ok',):
                raise ValueError('bad backup')
            src.backup(dst)
        finally: dst.close(); src.close()
finally:
    os.unlink(path)
""".strip()


def version(tag):
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise ValueError("Invalid release version")
    return tuple(map(int, tag[1:].split(".")))


def descriptor(value, tag=None):
    if not isinstance(value, dict) or set(value) != {"version", "backend", "frontend"}:
        raise ValueError("Invalid release manifest")
    version(value["version"])
    if tag is not None and value["version"] != tag:
        raise ValueError("Release and manifest disagree")
    for key in ("backend", "frontend"):
        if not isinstance(value[key], str) or not DIGEST.fullmatch(value[key]):
            raise ValueError("Invalid image digest")
    return value


def get_json(url):
    req = Request(
        url,
        headers={"User-Agent": "comic-studio-updater", "Accept": "application/json"},
    )
    with urlopen(req, timeout=12) as reply:
        if not reply.url.startswith(
            (
                "https://api.github.com/",
                "https://github.com/",
                "https://release-assets.githubusercontent.com/",
                "https://objects.githubusercontent.com/",
                "https://github-releases.githubusercontent.com/",
            )
        ):
            raise ValueError("Unexpected release redirect")
        data = reply.read(131073)
        if len(data) > 131072:
            raise ValueError("Release response too large")
        return json.loads(data)


def latest_tag():
    try:
        release = get_json(f"https://api.github.com/repos/{REPO}/releases/latest")
    except HTTPError as err:
        if err.code == 404:
            return None
        raise
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name")
    version(tag)
    if not any(
        a.get("name") == "comic-release.json" for a in release.get("assets", [])
    ):
        return None
    return tag


def manifest(tag):
    version(tag)
    return descriptor(
        get_json(
            f"https://github.com/{REPO}/releases/download/{tag}/comic-release.json"
        ),
        tag,
    )


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def atomic(path, value, mode=0o600):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), mode)
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
        dirfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        Path(tmp).unlink(missing_ok=True)


def request(path):
    # The web process can write this directory. Never follow links, block on a FIFO,
    # execute request-supplied paths, or read arbitrary-sized inputs as root.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 128:
            raise ValueError("Invalid mailbox size/type")
        payload = json.loads(file.read(129))
        if not isinstance(payload, dict) or set(payload) != {"version"}:
            raise ValueError("Invalid mailbox schema")
        version(payload["version"])
        return payload["version"]


class Updater:
    def __init__(self, root, checkout, project, drain=120):
        self.root = root
        self.checkout = checkout
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project):
            raise ValueError("Invalid Compose project name")
        self.project = project
        self.drain = drain
        self.inbox = root / "inbox"
        self.public = root / "status"
        self.backups = root / "backups"
        self.status = self.public / "status.json"
        self.installed = root / "installed.json"
        self.journal = root / "transaction.json"
        for directory in (root, self.inbox, self.public, self.backups):
            directory.mkdir(parents=True, exist_ok=True)

    def announce(self, phase, current, available=None, checked=None):
        atomic(
            self.status,
            {
                "phase": phase,
                "current": current,
                "available": available,
                "checked": checked or int(time.time()),
            },
            0o644,
        )

    def compose(self, rel, *args, **io):
        env = os.environ | {"COMIC_VERSION": rel["version"]}
        for name in ("backend", "frontend"):
            env[f"COMIC_{name.upper()}_IMAGE"] = f"{REGISTRY}{name}@{rel[name]}"
        return subprocess.run(
            [
                "docker",
                "compose",
                "--project-name",
                self.project,
                "--env-file",
                str(self.checkout / ".env"),
                "-f",
                str(self.checkout / "deploy/docker-compose.yml"),
                "-f",
                str(self.checkout / "deploy/compose.release.yml"),
                *args,
            ],
            env=env,
            cwd=self.checkout,
            check=True,
            timeout=240,
            **io,
        )

    def pull(self, rel):
        self.compose(rel, "pull", "--policy", "always")

    def start(self, rel):
        self.compose(
            rel,
            "up",
            "-d",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            "--wait-timeout",
            "90",
        )

    def backup(self, rel, dest):
        with dest.open("xb") as stream:
            self.compose(
                rel,
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "--pull",
                "never",
                "backend",
                "python",
                "-c",
                COPY_DB,
                "backup",
                stdout=stream,
            )
            stream.flush()
            os.fsync(stream.fileno())
        with sqlite3.connect(f"file:{dest}?mode=ro", uri=True) as db:
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Invalid SQLite backup")
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='generation_job'"
            ).fetchone():
                raise ValueError("Missing tables in SQLite backup")

    def restore(self, rel, source):
        with source.open("rb") as stream:
            self.compose(
                rel,
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "--pull",
                "never",
                "backend",
                "python",
                "-c",
                COPY_DB,
                "restore",
                stdin=stream,
            )

    def drain_jobs(self, rel):
        deadline = time.monotonic() + self.drain
        while True:
            result = self.compose(
                rel,
                "exec",
                "-T",
                "worker",
                "python",
                "-c",
                JOBS,
                capture_output=True,
                text=True,
            )
            if int(result.stdout.strip()) == 0:
                return
            if time.monotonic() >= deadline:
                raise TimeoutError("Generation jobs did not drain; no jobs lost")
            time.sleep(3)

    def rollback(self, current):
        state = read(self.journal)
        target = descriptor(state["target"])
        self.announce("rolling_back", current["version"], target["version"])
        try:
            if state["backup"]:
                name = state["backup"]
                if not re.fullmatch(r"before-v[0-9.]+-[0-9]+\.db", name):
                    raise ValueError("Invalid recovery backup name")
                self.compose(target, "stop", "frontend", "backend", "worker")
                self.restore(current, self.backups / name)
            self.start(current)
        except Exception:
            self.announce("recovery_required", current["version"], target["version"])
            raise
        self.journal.unlink(missing_ok=True)
        self.announce("failed", current["version"], target["version"])

    def apply(self, current, target):
        old, new = current["version"], target["version"]
        try:
            # Pull first so a registry failure does not interrupt production.
            self.pull(target)
        except Exception:
            self.announce("failed", old, new)
            raise
        self.announce("draining", old, new)
        state = {"target": target, "backup": None}
        atomic(self.journal, state)
        try:
            self.drain_jobs(current)
            self.compose(current, "stop", "backend")
            # Catch work accepted before maintenance became visible to the web process.
            self.drain_jobs(current)
            self.compose(current, "stop", "worker")
            self.announce("installing", old, new)
            backup_name = f"before-{old}-{time.time_ns()}.db"
            self.backup(current, self.backups / backup_name)
            state["backup"] = backup_name
            atomic(self.journal, state)
            self.start(target)
            atomic(self.installed, target)
        except Exception:
            self.rollback(current)
            raise
        self.journal.unlink(missing_ok=True)
        self.announce("done", new)

    def tick(self, *, recover=False):
        current = descriptor(read(self.installed))
        pending = self.inbox / "request.json"
        if self.journal.is_file():
            if read(self.status).get("phase") == "recovery_required" and not recover:
                return  # Repeated restore requires a host administrator.
            state = read(self.journal)
            if state.get("target") == current:
                self.announce("done", current["version"])
                self.journal.unlink()
            else:
                self.rollback(current)
            return
        old = current["version"]
        if pending.is_symlink() or pending.exists():
            try:
                tag = request(pending)
                if version(tag) <= version(old) or latest_tag() != tag:
                    raise ValueError("Request is not for the latest trusted release")
                target = manifest(tag)
                self.announce("preparing", old, tag)
            except Exception:
                self.announce("failed", old)
                raise
            finally:
                pending.unlink(missing_ok=True)
            self.apply(current, target)
            return
        state = read(self.status)
        if state.get("phase") in {
            "preparing",
            "draining",
            "installing",
            "rolling_back",
        }:
            # No transaction exists, so any interrupted preliminary work cannot have
            # started a migration. Don't leave the button or application stuck.
            self.announce("failed", old, state.get("available"))
            return
        if (
            state.get("current") == old
            and int(time.time()) - state.get("checked", 0) < INTERVAL
        ):
            return
        try:
            candidate = latest_tag()
            available = (
                candidate if candidate and version(candidate) > version(old) else None
            )
        except Exception:
            self.announce("checking_error", old)
            raise
        self.announce("idle", old, available)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--project", default="deploy")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--bootstrap", metavar="VERSION")
    mode.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    # All privileged configuration comes from the locally installed systemd service.
    updater = Updater(ROOT, args.checkout.resolve(strict=True), args.project)
    # The Compose backend currently runs UID 0; keep these directories root-owned.
    updater.public.chmod(0o755)
    with (ROOT / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if args.bootstrap:
            if updater.installed.exists():
                raise SystemExit("Already initialized; use the application to update")
            rel = manifest(args.bootstrap)
            updater.pull(rel)
            updater.start(rel)
            atomic(updater.installed, rel)
            updater.announce("idle", rel["version"], checked=1)
        else:
            updater.tick(recover=args.recover)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"comic-studio update failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None
