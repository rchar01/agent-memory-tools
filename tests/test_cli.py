import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_memory_tools.cli import main
from agent_memory_tools.maintenance import verify


@pytest.fixture
def command(tmp_path, capsys):
    def run(*args, expected=0, data=None):
        argv = ["--db", str(tmp_path / "memory.db"), *args]
        if data is not None:
            path = tmp_path / "input.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            argv += ["--input", str(path)]
        assert main(argv) == expected
        out, err = capsys.readouterr()
        if expected:
            assert out == "" and err
            return err
        assert err == ""
        return json.loads(out)

    return run


def test_init_remember_verify_recall_and_history(command):
    command("init")
    entry = {
        "id": "auth-token-format", "tags": ["auth", "jwt", "dashboard"], "importance": 0.9,
        "summary": "JWT validation happens in shared backend middleware.",
        "decisions": ["Do not parse JWT tokens directly inside route handlers."],
        "related_projects": ["dashboard", "workers"],
        "files": ["src/middleware/auth.ts", "src/auth/jwt.ts"],
    }
    assert command("remember", "--project", "backend", data=entry)["revision"] == 1
    assert command("verify") == {"ok": True, "memories": 1, "active": 1, "previous_revisions": 0}
    args = ["recall", "--project", "dashboard", "--query", "dashboard token"]
    assert command(*args) == {"memories": []}
    hit, = command(*args, "--allow-related", "backend", "--explain")["memories"]
    assert hit["id"] == entry["id"]
    assert hit["decisions"] == entry["decisions"]
    assert hit["match"] == "full-text"
    change = {"id": hit["id"], "expected_revision": 1, "summary": "Validate API keys."}
    assert command("update", "--project", "backend", data=change)["revision"] == 2
    command("archive", "--project", "backend", "--id", hit["id"],
            "--expected-revision", "2", "--reason", "Documented.")
    versions = command("history", "--project", "backend", "--id", hit["id"])["revisions"]
    assert versions[0]["summary"] == entry["summary"]
    assert versions[-1]["archive_reason"] == "Documented."
    assert command("verify")["active"] == 0


def test_secret_rejected_without_printing_value(command):
    command("init")
    token = "abcdefghijklmnopqrstuvwxyz123456"
    error = command(
        "remember", "--project", "backend", data={"summary": f"API_KEY={token}"}, expected=1,
    )
    assert "secret" in error and token not in error
    assert command("verify")["memories"] == 0


def test_supersede_excludes_old_id(command):
    command("init")
    for name in ("old", "new"):
        command("remember", "--project", "api", data={"id": name, "summary": "Auth token."})
    command("update", "--project", "api",
            data={"id": "old", "expected_revision": 1, "superseded_by": "new"})
    hits = command("recall", "--project", "api", "--query", "auth")["memories"]
    assert [entry["id"] for entry in hits] == ["new"]
    assert command("verify")["active"] == 1


def test_backup_creates_one_file_and_preserves_existing_snapshot(command, tmp_path):
    command("init")
    path = tmp_path / "my backup.db"
    assert command("backup", "--output", str(path)) == {"backup": str(path)}
    before = path.read_bytes()
    command("backup", "--output", str(path), expected=1)
    assert path.read_bytes() == before and verify(path)["ok"]


@pytest.mark.parametrize("text", [
    "[]", "false", "invalid", "summary: yaml", '{"summary":"one","summary":"two"}',
    '{"summary":"unsafe","importance":NaN}', " " * 65537,
])
def test_reject_invalid_json(command, tmp_path, text):
    command("init")
    source = tmp_path / "data.json"
    source.write_text(text)
    command("remember", "--project", "demo", "--input", str(source), expected=1)
    assert command("verify")["memories"] == 0


def test_database_environment_and_workspace_binding(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("AGENT_MEMORY_DB", raising=False)
    monkeypatch.setenv("AGENT_MEMORY_DIR", str(tmp_path / "directory"))
    assert main(["init"]) == 1
    assert "use --db or AGENT_MEMORY_DB" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    target = tmp_path / "other.db"
    monkeypatch.setenv("AGENT_MEMORY_DB", str(target))
    assert main(["init"]) == 0
    assert verify(target)["ok"]
    capsys.readouterr()
    assert main(["serve", "--project", "app", "--workspace", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert not captured.out and "workspace" in captured.err
    monkeypatch.delenv("AGENT_MEMORY_DIR")
    monkeypatch.delenv("AGENT_MEMORY_DB")
    assert main(["init"]) == 0
    assert verify(tmp_path / ".local/share/agent-memory-tools/memory.db")["ok"]


def test_core_only_stdin_and_missing_mcp_diagnostic(tmp_path):
    def run(*args, data=None):
        return subprocess.run(
            [sys.executable, "-B", "-S", "-m", "agent_memory_tools.cli",
             "--db", str(tmp_path / "local.db"), *args],
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
            input=data, capture_output=True, text=True, cwd=tmp_path, timeout=10, check=False,
        )

    assert run("init").returncode == 0
    created = run("remember", "--project", "demo", "--input", "-", data='{"summary":"Use Qt."}')
    assert created.returncode == 0 and json.loads(created.stdout)["id"] == "use-qt"
    assert json.loads(run("verify").stdout)["active"] == 1
    missing = run("serve", "--project", "demo", "--workspace", str(tmp_path))
    assert missing.returncode == 1 and not missing.stdout
    assert "agent-memory-tools[mcp]" in missing.stderr


def test_safety_switches_must_be_explicit(tmp_path):
    for args in (
        ["serve", "--project", "test"],
        ["serve", "--project", "test", "--workspace", str(Path.cwd()), "--allow-w"],
        ["serve", "--project", "test", "--workspace", str(Path.cwd()), "--allow-r", "other"],
    ):
        with pytest.raises(SystemExit) as result:
            main(["--db", str(tmp_path / "not-used.db"), *args])
        assert result.value.code == 2
