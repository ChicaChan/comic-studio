"""验证已有作品升到 0003 时会保留身份和子资源。"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_upgrade_legacy_four_panel_project(tmp_path):
    database = tmp_path / "migration.db"

    def migrate(command, revision):
        subprocess.run(
            [sys.executable, "-m", "alembic", command, revision],
            cwd=ROOT,
            env={**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{database}"},
            check=True,
            capture_output=True,
        )

    migrate("upgrade", "0002")
    with sqlite3.connect(database) as conn:
        conn.execute(
            'INSERT INTO "user" (id, email, password_hash) VALUES (1, ?, ?)',
            ("legacy@example.test", "占位"),
        )
        conn.execute(
            "INSERT INTO project (id, owner_id, title, genre, style) VALUES (1, 1, ?, ?, ?)",
            ("旧作", "日常", "黑白"),
        )
        conn.execute('INSERT INTO page (project_id, "index", layout) VALUES (1, 0, ?)', ("2x2",))
    migrate("upgrade", "head")
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT title, idea, format FROM project").fetchone() == (
            "旧作",
            "",
            "four_panel",
        )
        assert conn.execute("SELECT project_id, layout FROM page").fetchone() == (1, "2x2")
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    migrate("downgrade", "0002")
    with sqlite3.connect(database) as conn:
        columns = {c[1] for c in conn.execute("PRAGMA table_info(project)")}
        assert columns.isdisjoint({"idea", "format"})
        assert conn.execute("SELECT title FROM project").fetchone() == ("旧作",)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
