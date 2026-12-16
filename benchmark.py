"""Deterministic offline retrieval benchmark; temporary data only."""
import argparse
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import recall

TOPICS = ["日程", "库存", "天气", "报表", "运输", "食堂", "维护", "培训"]
THREAD = "bench"
QUERIES = ["海盐焦糖", "lantern invoice", "库存", "回执"]
CLOCK = time.perf_counter


def sample(i):
    topic = TOPICS[i % len(TOPICS)]
    extra = " 海盐焦糖" if i % 997 == 0 else ""
    label = "lantern invoice" if i % 1231 == 0 else "ordinary ticket"
    return {"user": f"{topic}记录第{i}号：请核对{extra}本月明细。",
            "assistant": f"回执 {i} / {label} / zone {i % 37}"}


def measure(fn, repeat):
    t = CLOCK()
    result = fn()
    first = CLOCK() - t
    times = []
    for _ in range(repeat):
        t = CLOCK()
        again = fn()
        times.append(CLOCK() - t)
        if result != again:
            raise RuntimeError("inconsistent retrieval")
    return result, first * 1000, statistics.median(times) * 1000


def bench(path, size, repeat):
    db = recall.connect(path)
    start = CLOCK()
    for base in range(0, size, 5000):
        with db:
            for i in range(base, min(size, base + 5000)):
                recall.add(db, THREAD, sample(i))
    elapsed = CLOCK() - start
    print(f"\n{size:,} turns | {elapsed:.2f} s build | {path.stat().st_size / 2**20:.2f} MiB")
    print("query | first ms | median ms | BM25 ms | scan median ms | top-5 overlap | chars")
    for q in QUERIES:
        def lookup(scan=False, rank=False):
            rows = recall.search(db, THREAD, q, scan=scan, rank=rank)
            return list(recall.results(rows, q, "both", 1200))
        lines, first, median = measure(lookup, repeat)
        ranked, _, rank_ms = measure(lambda: lookup(rank=True), repeat)
        other, _, scan_ms = measure(lambda: lookup(True), repeat)
        for result in (lines, other, ranked):
            if len(result) != 5 or not all(q in line for line in result):
                raise RuntimeError(f"invalid results: {result}")
        print(f"{q} | {first:.3f} | {median:.3f} | {rank_ms:.3f} | {scan_ms:.3f} | "
              f"{len(set(lines) & set(other))}/5 | {sum(len(s)+1 for s in lines)}")
    # A unique early turn: prove that newest-first still reaches the start.
    target = size // 1000
    for scan in (False, True):
        rows, _, ms = measure(lambda: [r["id"] for r in recall.search(
            db, THREAD, f"第{target}号", role="user", scan=scan, limit=1)], repeat)
        if rows != [target + 1]:
            raise RuntimeError("missed early turn")
        print(f"early scan={scan}: {ms:.3f} ms")
    # Worst case for a reverse scan: a query with zero hits.
    for scan in (False, True):
        result, _, ms = measure(lambda: list(recall.search(db, THREAD, "无此档案", scan=scan)), repeat)
        if result:
            raise RuntimeError("false match")
        print(f"absent scan={scan}: {ms:.3f} ms")
    check = db.execute("PRAGMA integrity_check").fetchone()[0]
    if check != "ok":
        raise RuntimeError(check)
    db.execute("INSERT INTO terms(terms) VALUES('integrity-check')")
    db.close()
    print("integrity: ok")
    cmd = [sys.executable, "-I", "-S", recall.__file__, "--db", str(path),
           "--thread", THREAD, "search", "海盐焦糖"]
    output, _, ms = measure(lambda: subprocess.check_output(cmd), repeat)
    if len(output.splitlines()) != 5:
        raise RuntimeError("failed CLI search")
    print(f"CLI incl. startup: {ms:.3f} ms")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sizes", type=int, nargs="*", default=[10000])
    p.add_argument("--repeat", type=int, default=3)
    args = p.parse_args()
    if args.repeat < 1 or min(args.sizes) < 10000:
        p.error("repeat must be positive and each size at least 10000")
    print(platform.system(), platform.machine(), platform.python_version(), sqlite3.sqlite_version)
    for n in args.sizes:
        with tempfile.TemporaryDirectory() as tmp:
            bench(Path(tmp) / "bench.db", n, args.repeat)
