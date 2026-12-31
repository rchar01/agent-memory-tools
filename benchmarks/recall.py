"""Measure scoped recall on synthetic data: PYTHONPATH=src python3 benchmarks/recall.py."""

import sqlite3
import sys
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from agent_memory_tools.maintenance import initialize, verify
from agent_memory_tools.records import Memory, compact
from agent_memory_tools.store import MemoryStore, insert, transaction


def examples(path: Path) -> None:
    initialize(path)
    store = MemoryStore(path, "billing", related_projects=("api",))
    store.remember(id="redis", summary="Billing integration tests require Redis.")
    store.remember(id="dash", summary="Worker cleanup.", files=["src/a-b.py"])
    store.remember(id="underscore", summary="Worker startup.", files=["src/a_b.py"])
    store.remember(id="legacy", summary="Deprecated JWT.")
    store.update("legacy", expected_revision=1, superseded_by="redis")
    api = MemoryStore(path, "api")
    api.remember(id="shared", summary="Preserve payload format.", related_projects=["billing"])
    api.remember(id="private", summary="Internal payload format.")
    cases = (
        ("exact", "src/a_b.py", {"underscore"}),
        ("keyword", "integration Redis", {"redis"}),
        ("ambiguous", "worker", {"dash", "underscore"}),
        ("paraphrase without shared terms", "payment checks cache service", {"redis"}),
        ("unrelated", "filesystem", set()),
        ("superseded", "JWT", set()),
        ("linked", "payload", {"shared"}),
    )
    for label, query, relevant in cases:
        result = store.recall(query=query, include_related=True)
        found = [item["id"] for item in result["memories"]]
        print(f"{label}: relevant {sorted(relevant)}, returned {found} ({len(compact(result))} chars)")


def timings(path: Path, *, shared: bool) -> None:
    entries = tuple(
        Memory(
            id=f"entry-{i}", project="other" if shared and i % 10 == 9 else "sample",
            summary=f"Check database migration {i}.",
            tags=["billing" if i % 20 == 0 else "backend"],
            files=[f"src/package/module_{i}.py"], created_at="2026-01-01", updated_at="2026-01-01",
        )
        for i in range(10_000)
    )
    initialize(path)
    with transaction(path, write=True) as db:
        for entry in entries:
            insert(db, entry)
    assert verify(path)["memories"] == len(entries)
    store = MemoryStore(path, "sample", read_only=True)
    visible = sum(entry.project == store.project for entry in entries)
    print(f"{len(entries)} records, {visible} visible, {path.stat().st_size / (1 << 20):.2f} MiB database")
    for label, query, count in (
        ("exact path", "src/package/module_500.py", 1),
        ("500 keyword matches", "billing", 3),
        ("all visible", "database", 3),
        ("no match", "absent", 0),
    ):
        store.recall(query=query)
        samples = []
        for _ in range(51):
            start = perf_counter_ns()
            result = store.recall(query=query)
            samples.append((perf_counter_ns() - start) / 1e6)
            assert len(result["memories"]) == count and len(compact(result)) <= 2000
            assert all(hit["project"] == store.project for hit in result["memories"])
        p95 = quantiles(samples, n=20, method="inclusive")[18]
        print(f"{label}: median {median(samples):.2f} ms, p95 {p95:.2f} ms")


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}")
    with TemporaryDirectory() as folder:
        examples(Path(folder) / "examples.db")
        timings(Path(folder) / "single.db", shared=False)
        timings(Path(folder) / "shared.db", shared=True)
