import re
import subprocess
from datetime import datetime, timezone as dt_tz
from pathlib import Path

from newsletter import tasks

ROOT = Path(__file__).resolve().parents[2]


def test_dockerignore_excludes_secrets():
    lines = {l.strip() for l in (ROOT / ".dockerignore").read_text().splitlines()}
    assert {".env", "data/", ".claude/skills/newsletter-collect/.env"} <= lines
    assert not lines & {"voice", "voice/", ".claude", ".claude/", ".claude/*"}


def test_voice_files_present():
    text = (ROOT / ".claude/skills/newsletter-draft/SKILL.md").read_text()
    paths = set(re.findall(r"`(voice/[^`\s]+)`", text))
    assert paths
    assert [p for p in paths if not (ROOT / p).exists()] == []


def test_mcp_uses_installed_binary():
    assert '"command": "notion-mcp-server"' in (ROOT / ".mcp.json").read_text()


def test_backup_runs_daily_at_3am_toronto():
    # Huey crontabs are UTC: 07:00 UTC = 03:00 EDT (02:00 EST in winter)
    fires = [h for h in range(24) for m in (0, 1)
             if tasks.backup_task.task_class().validate_datetime(
                 datetime(2026, 7, 1, h, m, tzinfo=dt_tz.utc).replace(tzinfo=None))]
    assert fires == [7]


def test_backup_script_keeps_newest_14(tmp_path):
    import sqlite3
    db = tmp_path / "db.sqlite3"
    sqlite3.connect(db).execute("create table t(x)").connection.close()
    (tmp_path / "backups").mkdir()
    for d in range(1, 21):
        (tmp_path / "backups" / f"db-2026-01-{d:02d}.sqlite3").write_text("x")
    subprocess.run(["sh", ROOT / "deploy/backup.sh"], check=True, env={"DATA_DIR": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})
    kept = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert len(kept) == 14 and "db-2026-01-01.sqlite3" not in kept and "db-2026-01-20.sqlite3" in kept


def test_worker_flushes_stale_locks():
    # a SIGTERM mid-run leaves Huey's lock (no TTL); -f clears it on start or the task never runs again
    cmd = re.search(r"command: (python manage.py run_huey.*)", (ROOT / "compose.yaml").read_text()).group(1)
    assert "-f" in cmd.split()
