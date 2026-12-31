"""Check release artifacts without building in the developer's checkout."""

import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

SCRIPTS = ("scripts/build", "scripts/devshell", "scripts/in-container", "scripts/lint", "scripts/test")


def test_full_run_rejects_missing_test_modules(tmp_path):
    root = Path(__file__).resolve().parents[1]
    (tmp_path / "scripts").mkdir()
    shutil.copy(root / "scripts/test", tmp_path / "scripts")
    (tmp_path / "tests").mkdir()
    modules = [path.relative_to(root) for path in (root / "tests").glob("test_*.py")]
    for module in modules:
        (tmp_path / module).touch()

    for module in modules:
        (tmp_path / module).unlink()
        result = subprocess.run(
            ["bash", "scripts/test"], cwd=tmp_path, capture_output=True, text=True, timeout=10, check=False,
        )
        assert result.returncode != 0 and f"Missing required suite: {module}" in result.stderr
        (tmp_path / module).touch()


@pytest.mark.parametrize("command", [
    [sys.executable, "-m", "build", "--no-isolation"],
    ["bash", "scripts/build"],
], ids=["setuptools", "development"])
def test_archives_exclude_local_files_and_account_names(tmp_path, command):
    root = Path(__file__).resolve().parents[1]
    required = set()
    for pattern in (
        "CHANGELOG.md", "LICENSE", "MANIFEST.in", "Makefile", "NEWS.md", "README.md",
        "pyproject.toml", "setup.cfg",
        ".containerignore", "Containerfile.dev", "scripts/sources.sh", *SCRIPTS,
        "assets/brand/README.md", "assets/brand/agent-memory-tools-forge-icon.svg",
        "assets/brand/agent-memory-tools-forge-icon-tokens.css",
        "assets/brand/agent-memory-tools-forge-avatar-transparent-512.png",
        "assets/brand/agent-memory-tools-forge-avatar-light-512.png",
        "benchmarks/recall.py", "docs/*.md", "integrations/opencode/*.md",
        "integrations/opencode/*.example", "src/agent_memory_tools/*.py",
        "src/agent_memory_tools/schema.sql", "tests/test_*.py",
    ):
        paths = list(root.glob(pattern))
        assert paths, f"Missing distribution input: {pattern}"
        for path in paths:
            assert path.is_file() and path.resolve() == path
            name = path.relative_to(root)
            required.add(str(name))
            target = tmp_path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, target)

    marker = b"# " + uuid4().hex.encode()
    local = [
        ".env", "AGENTS.md", "AUTHORS.local", "NEWS.draft.md", "CHANGELOG.local.md",
        "docs/internal/example.md",
        "docs/draft.md", "integrations/opencode/local.example",
        "src/agent_memory_tools/memory.db", "src/other/__init__.py",
        "src/agent_memory_tools/local.py", "tests/test_local.py",
        "build/package/lib/agent_memory_tools/stale.py", "scripts/local", "assets/brand/draft.svg",
        ".opencode/agents/local.md", "opencode.json",
    ]
    for name in local:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(marker)
    # Setuptools can reuse a cached file list even after MANIFEST.in changes.
    cache = tmp_path / "src/agent_memory_tools.egg-info/SOURCES.txt"
    cache.parent.mkdir()
    cache.write_text("\n".join(local), encoding="utf-8")
    # The last include must work even when the editor omits the final newline.
    manifest = tmp_path / "MANIFEST.in"
    manifest.write_bytes(manifest.read_bytes().rstrip(b"\n"))
    # Exercise both the backend's cached manifest and the clean development build.
    subprocess.run(
        command, env={**os.environ, "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"},
        cwd=tmp_path, check=True, timeout=60,
    )
    with tarfile.open(next((tmp_path / "dist").glob("*.tar.gz"))) as source:
        assert all(m.uid == m.gid == 0 and m.uname == m.gname == "root" for m in source)
        files = {m.name.split("/", 1)[1]: source.extractfile(m).read() for m in source if m.isfile()}
        assert required <= files.keys()
        logo = re.search(rb'<img [^>]*src="([^"]+)"', files["README.md"])
        assert logo and logo[1].decode() in files
        for member in source:
            if member.name.split("/", 1)[-1] in SCRIPTS:
                assert member.mode & 0o111, member.name
        assert files.keys().isdisjoint(local)
        assert all(marker not in data for data in files.values())
    with zipfile.ZipFile(next((tmp_path / "dist").glob("*.whl"))) as wheel:
        modules = {name for name in wheel.namelist() if name.startswith("agent_memory_tools/")}
        assert modules == {name.removeprefix("src/") for name in required if name.startswith("src/")}
        assert all(marker not in wheel.read(name) for name in wheel.namelist())


@pytest.mark.parametrize("link", ["input", "dist"])
def test_build_rejects_symlinks_before_writing(tmp_path, link):
    root = Path(__file__).resolve().parents[1]
    project = tmp_path / "checkout with spaces"
    (project / "scripts").mkdir(parents=True)
    for name in ("scripts/build", "scripts/sources.sh"):
        shutil.copy(root / name, project / name)
    (project / "MANIFEST.in").write_text("include README.md\n")
    if link == "input":
        outside = tmp_path / "notes.md"
        outside.write_text("Synthetic local file")
        (project / "README.md").symlink_to(outside)
        expected = "unsafe project file"
    else:
        (project / "README.md").write_text("Example")
        (project / "dist").symlink_to(tmp_path / "missing", target_is_directory=True)
        expected = "local dist directory"

    result = subprocess.run(
        ["bash", "scripts/build"], cwd=project, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode != 0 and expected in result.stderr
    assert not (project / "dist").exists()
