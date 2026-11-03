#!/usr/bin/env python3
"""PreToolUse guard (see .claude/settings.json). Exit 2 blocks the tool call.

Rules that must hold every time:
1. Commands that can touch the database (alembic upgrade/downgrade/stamp, uvicorn, pytest, seed/reset scripts)
   must set DATABASE_URL inline to a localhost URL, because backend/.env is the production database.
2. Never edit/write .env files or gcs-key.json.
3. Never edit an Alembic migration that is already committed (write a new one instead).
"""
import json
import os
import re
import subprocess
import sys


def block(msg):
    print(f"BLOCKED by .claude/hooks/guard.py: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return  # never break the session on malformed input
    tool = data.get("tool_name", "")
    ti = data.get("tool_input", {}) or {}

    if tool == "Bash":
        cmd = ti.get("command", "")
        risky = re.search(
            r"alembic(\.exe)?\s+(upgrade|downgrade|stamp)\b|\buvicorn\b|\bpytest\b"
            r"|python\S*\s+(\S*[/\\])?(full_reset_db|seed|backup_db|create_enums|create_zones_tables|check_user"
            r"|check_enums|check_zones_tables|verify_zones|test_regions|test_simple_regions)\.py\b",
            cmd,
        )
        if risky and not re.search(r"DATABASE_URL=\S*@(localhost|127\.0\.0\.1)[:/]", cmd):
            block(
                "this command can reach the production DB (backend/.env). Prefix it with "
                '`export DATABASE_URL="postgresql+asyncpg://test:test@localhost:5433/securitypro_test";` '
                "(start it with docker compose -f docker-compose.test.yml up -d --wait)."
            )
        return

    path = (ti.get("file_path") or "").replace("\\", "/")
    if not path:
        return
    if re.search(r"(^|/)\.env(\.[^/]*)?$|gcs-key\.json$", path):
        block("secret files must not be edited by Claude.")
    if re.search(r"backend/alembic/versions/[^/]+\.py$", path):
        try:
            r = subprocess.run(
                ["git", "-C", os.path.dirname(path), "ls-files", "--error-unmatch", os.path.basename(path)],
                capture_output=True,
                timeout=5,
            )
            if r.returncode == 0:
                block("this migration is already committed (treated as applied). Create a new migration instead.")
        except (OSError, subprocess.SubprocessError):
            return


main()
