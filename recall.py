#!/usr/bin/env python3
"""Local, thread-scoped conversation history. Output is UTF-8 JSON Lines."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

# Make every Han character a token so phrases of any length are searchable.
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
FIELDS = "id,thread,created,key,user,assistant"
SCHEMA = """
CREATE TABLE IF NOT EXISTS turns(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    key TEXT, user TEXT NOT NULL, assistant TEXT NOT NULL, UNIQUE(thread,key)
);
CREATE INDEX IF NOT EXISTS neighbors ON turns(thread,id);
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(
    user, assistant, tokenize='unicode61 remove_diacritics 0'
);
PRAGMA user_version=1;
"""


def connect(path, create=True):
    path = Path(path).expanduser()
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path.resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw"),
                         uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0 and create:
        with db:
            db.execute("BEGIN IMMEDIATE")
            # Another writer may have finished initialization while we waited.
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    raise ValueError("not an empty recall database")
                for statement in SCHEMA.strip().split(";"):
                    if statement.strip():
                        db.execute(statement)
    elif version != 1:
        raise ValueError("unsupported database version")
    if [row[1] for row in db.execute("PRAGMA table_info(turns)")] != FIELDS.split(","):
        raise ValueError("not an agent-chat-recall archive")
    return db


def folded(text):
    return unicodedata.normalize("NFKC", text).casefold()


def tokens(text):
    return HAN.sub(r" \g<0> ", folded(text))


def add(db, thread, item):
    if not isinstance(item, dict) or not {"user", "assistant"} <= item.keys():
        raise ValueError("expected a JSON object with user and assistant strings")
    if item.keys() - set(FIELDS.split(",")):
        raise ValueError("unknown input field")
    if item.get("thread", thread) != thread:
        raise ValueError("thread mismatch")
    u, a, key = item["user"], item["assistant"], item.get("key")
    if not all(isinstance(v, str) for v in (u, a)) or not (u or a):
        raise ValueError("expected two strings, at least one nonempty")
    if key is not None and (not isinstance(key, str) or not key.strip()):
        raise ValueError("key must be a nonempty string")
    if "created" in item and not isinstance(item["created"], str):
        raise ValueError("created must be a string")
    cur = db.execute("""INSERT INTO turns(thread,key,user,assistant,created)
        VALUES (?,?,?,?,coalesce(?,CURRENT_TIMESTAMP))
        ON CONFLICT(thread,key) DO NOTHING""", (thread, key, u, a, item.get("created")))
    if not cur.rowcount:
        row = db.execute("SELECT * FROM turns WHERE thread=? AND key=?", (thread, key)).fetchone()
        if (row["user"], row["assistant"]) != (u, a):
            raise ValueError("key already used with different text")
        return row["id"]
    db.execute("INSERT INTO terms(rowid,user,assistant) VALUES (?,?,?)",
               (cur.lastrowid, tokens(u), tokens(a)))
    return cur.lastrowid


def get(db, thread, ident):
    row = db.execute("SELECT * FROM turns WHERE thread=? AND id=?", (thread, ident)).fetchone()
    if row is None:
        raise ValueError("no such id in this thread")
    return row


def change(db, thread, ident, patch):
    old = get(db, thread, ident)
    db.execute("DELETE FROM terms WHERE rowid=?", (ident,))
    if patch is None:
        db.execute("DELETE FROM turns WHERE id=?", (ident,))
        return
    if not isinstance(patch, dict) or not patch or patch.keys() - {"user", "assistant"}:
        raise ValueError("edit expects user and/or assistant")
    row = dict(old, **patch)
    u, a = row["user"], row["assistant"]
    if not all(isinstance(v, str) for v in (u, a)) or not (u or a):
        raise ValueError("invalid edited text")
    db.execute("UPDATE turns SET user=?,assistant=? WHERE id=?", (u, a, ident))
    db.execute("INSERT INTO terms(rowid,user,assistant) VALUES (?,?,?)",
               (ident, tokens(u), tokens(a)))


def search(db, thread, query, role="both", limit=5, scan=False, rank=False):
    parts = folded(query).split()
    if not parts:
        raise ValueError("empty query")
    if len(parts) > 64 or len(query) > 2048:
        raise ValueError("use at most 64 search terms and 2048 characters")
    if role not in ("user", "assistant", "both"):
        raise ValueError("invalid role")
    columns = ["user", "assistant"] if role == "both" else [role]
    if scan:
        # Reference implementation for punctuation and substring search.
        def matches(*texts):
            blocks = [folded(t) for t in texts]
            return all(any(p in t for t in blocks) for p in parts)
        db.create_function("matches", len(columns), matches)
        return db.execute(f"""SELECT * FROM turns WHERE thread=?
            AND matches({','.join(columns)}) ORDER BY id DESC LIMIT ?""", (thread, limit))
    if any(not any(c.isalnum() for c in p) for p in parts):
        raise ValueError("use --scan for punctuation")
    phrases = ['"' + tokens(p).replace('"', '""') + '"' for p in parts]
    expr = " AND ".join(phrases)
    if role != "both":
        expr = role + " : (" + expr + ")"
    order = "bm25(terms), t.id DESC" if rank else "terms.rowid DESC"
    return db.execute(f"""SELECT t.* FROM terms CROSS JOIN turns t ON t.id=terms.rowid
        WHERE terms MATCH ? AND t.thread=? ORDER BY {order} LIMIT ?""",
                      (expr, thread, limit))


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def excerpt(row, query, role, width):
    """Prefer a visible match. Always return source text, never index tokens."""
    parts = sorted(folded(query).split(), key=len, reverse=True)
    cols = ["user", "assistant"] if role == "both" else [role]
    texts = {k: folded(row[k]) for k in cols}
    col, pos = next(((k, texts[k].index(p)) for p in parts for k in cols if p in texts[k]),
                    (cols[0], 0))
    body = row[col]
    if len(texts[col]) != len(body):
        # Case folding can expand characters such as ß. Map back to source.
        index = 0
        for offset, char in enumerate(body):
            index += len(folded(char))
            if index > pos:
                pos = offset
                break
    start = max(0, min(pos - width // 3, len(body) - width))
    return {"id": row["id"], "role": col, "excerpt": body[start:start + width]}


def results(rows, query, role, budget):
    """Bound the entire serialized output including LF, not just excerpt lengths."""
    for row in rows:
        width = min(240, budget)
        while width > 0:
            line = encode(excerpt(row, query, role, width))
            if len(line) + 1 <= budget:
                yield line
                budget -= len(line) + 1
                break
            width = max(width // 2, width - (len(line) + 1 - budget))
        else:
            return


def neighbors(db, thread, ident, n):
    center = get(db, thread, ident)
    before = db.execute("SELECT * FROM turns WHERE thread=? AND id<? ORDER BY id DESC LIMIT ?",
                        (thread, ident, n)).fetchall()
    yield from reversed(before)
    yield center
    yield from db.execute("SELECT * FROM turns WHERE thread=? AND id>? ORDER BY id LIMIT ?",
                          (thread, ident, n))


def run(db, args):
    t, cmd = args.thread, args.cmd
    if cmd == "search":
        if not 1 <= args.limit <= 100 or args.budget < 80:
            raise ValueError("limit must be 1..100 and budget at least 80")
        rows = search(db, t, args.query, args.role, args.limit, args.scan, args.rank)
        for line in results(rows, args.query, args.role, args.budget):
            print(line)
        return
    if cmd in ("read", "export"):
        if cmd == "read":
            if not 0 <= args.around <= 100:
                raise ValueError("around must be 0..100")
            rows = neighbors(db, t, args.id, args.around)
        else:
            rows = db.execute("SELECT * FROM turns WHERE thread=? ORDER BY id", (t,))
        for row in rows:
            print(encode(dict(row)))
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "add":
            result = {"id": add(db, t, json.load(sys.stdin))}
        elif cmd == "import":
            count = 0
            for line in sys.stdin:
                if line.strip():
                    add(db, t, json.loads(line))
                    count += 1
            result = {"processed": count}
        elif cmd in ("delete", "edit"):
            patch = json.load(sys.stdin) if cmd == "edit" else None
            if patch is None and cmd == "edit":
                raise ValueError("expected edit object")
            change(db, t, args.id, patch)
            result = {"id": args.id, "action": cmd}
        elif cmd == "reindex":
            db.execute("DELETE FROM terms")
            db.executemany("INSERT INTO terms(rowid,user,assistant) VALUES (?,?,?)",
                           ((i, tokens(u), tokens(a)) for i, u, a in
                            db.execute("SELECT id,user,assistant FROM turns")))
            result = {"reindexed": db.execute("SELECT count(*) FROM turns").fetchone()[0]}
    print(encode(result))


def location(env, fallback):
    root = Path(os.environ.get(env) or Path.home() / fallback).expanduser()
    if not root.is_absolute():
        raise ValueError(f"{env} must be absolute")
    return root / "agent-chat-recall"


def settings(args):
    config = location("XDG_CONFIG_HOME", ".config") / "config.json"
    saved = {}
    if config.exists():
        saved = json.loads(config.read_text(encoding="utf-8"))
        if not (isinstance(saved, dict) and isinstance(saved.get("db"), str)
                and Path(saved["db"]).is_absolute() and isinstance(saved.get("thread"), str)
                and saved["thread"].strip()):
            raise ValueError(f"invalid settings in {config}")
    override = args.db or os.environ.get("RECALL_DB")
    path = override or saved.get("db") or location("XDG_DATA_HOME", ".local/share") / "history.db"
    args.db = str(Path(path).expanduser().resolve())
    same = args.db == saved.get("db")
    if args.thread is None:
        args.thread = os.environ.get("RECALL_THREAD", saved["thread"] if same else "default")
    if not args.thread.strip():
        raise ValueError("empty thread")
    return config, saved


def persist(config, profile):
    import tempfile

    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=config.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(encode(profile) + "\n")
        os.replace(name, config)
    finally:
        Path(name).unlink(missing_ok=True)


def diagnose(db):
    # Take a write lock, test both tables, never commit diagnostic data.
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite quick_check failed")
        db.execute("DELETE FROM turns WHERE 0")
        db.execute("INSERT INTO terms(terms) VALUES('integrity-check')")
        if db.execute("SELECT (SELECT count(*) FROM turns) != (SELECT count(*) FROM terms)").fetchone()[0]:
            raise ValueError("index count mismatch; back up the database and run reindex")
    finally:
        db.rollback()


def selftest():
    """Exercise fresh CLI processes without reading the caller's settings or data."""
    import secrets
    import subprocess
    import tempfile

    script = str(Path(__file__).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "RECALL_"))}
        env.update(HOME=tmp, USERPROFILE=tmp)

        def call(*cmd, data=""):
            proc = subprocess.run([sys.executable, "-I", "-S", script, *cmd], env=env,
                                  cwd=tmp, input=data, capture_output=True, encoding="utf-8")
            if proc.returncode:
                raise ValueError(proc.stderr.strip() or "selftest subprocess failed")
            return [json.loads(line) for line in proc.stdout.splitlines()]

        key = secrets.token_hex(12)
        turn = {"user": "探针 " + key, "assistant": "saved", "key": key}
        call("--db", "probe.db", "--thread", "demo", "init")
        if call("status")[0]["db"] != str((Path(tmp) / "probe.db").resolve()):
            raise ValueError("database selection lost")
        written = call("add", data=encode(turn))
        if written != call("add", data=encode(turn)):
            raise ValueError("duplicate insertion")
        hits = call("search", "探针 " + key, "--role", "user")
        if len(hits) != 1 or hits[0]["id"] != written[0]["id"]:
            raise ValueError("cross-process search failed")
        rows = call("read", str(hits[0]["id"]))
        if (len(rows) != 1 or rows[0]["thread"] != "demo" or call("export") != rows
                or any(rows[0][k] != v for k, v in turn.items())):
            raise ValueError("cross-process retrieval failed")
        copied = ("--db", "restored.db", "--thread", "demo")
        call(*copied, "import", data=encode(rows[0]))
        if call(*copied, "export") != rows:
            raise ValueError("restore mismatch")
    print(encode({"selftest": "ok", "isolated": True, "cross_process": True, "restore": True}))


def dispatch(args):
    if args.cmd == "selftest":
        return selftest()
    explicit_db = bool(args.db)
    config, saved = settings(args)
    profile = {"db": args.db, "thread": args.thread}
    info = dict(profile, config=str(config), saved=saved or None, script=str(Path(__file__).resolve()))
    exists = Path(args.db).is_file()
    if not exists and args.cmd == "status":
        print(encode(dict(info, exists=False)))
        return
    if not exists and args.db == saved.get("db") and not (args.cmd == "init" and explicit_db):
        raise ValueError("saved database is missing; restore it or explicitly use --db PATH init")
    create = args.cmd in ("init", "add", "import") and not (exists and args.db == saved.get("db"))
    if not exists and not create:
        raise ValueError("database missing; check status or run init first")
    db = connect(args.db, create=create)
    try:
        if args.cmd == "threads":
            for name, count in db.execute("SELECT thread,count(*) FROM turns GROUP BY thread ORDER BY thread"):
                print(encode({"thread": name, "turns": count, "active": name == args.thread}))
        elif args.cmd in ("init", "status", "doctor"):
            if args.cmd != "status":
                diagnose(db)
                if os.name == "posix" and Path(args.db).stat().st_mode & 0o077:
                    info["warning"] = "check database permissions: group or other access enabled"
                info.update(doctor="ok", sqlite=sqlite3.sqlite_version, fts5=True,
                            python=sys.version.split()[0])
            if args.cmd == "init":
                persist(config, profile)
                info.update(saved=profile, initialized=True)
            n = db.execute("SELECT count(*) FROM turns WHERE thread=?", (args.thread,)).fetchone()[0]
            print(encode(dict(info, exists=True, turns=n)))
        else:
            run(db, args)
    finally:
        db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", help="database path (saved only by init)")
    p.add_argument("--thread", help="conversation label (saved only by init)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="initialize, diagnose and save the active database and thread")
    sub.add_parser("status", help="show paths, saved defaults and active turn count")
    sub.add_parser("threads", help="list threads with stored turns")
    sub.add_parser("doctor", help="check database health, write access and FTS5")
    sub.add_parser("selftest", help="test separate processes and JSONL restore in a temporary home")
    sub.add_parser("add", help="read one {user,assistant,key?} JSON object from stdin")
    sub.add_parser("import", help="read JSONL from stdin atomically; assign local IDs")
    sub.add_parser("export", help="print this thread as JSONL")
    sub.add_parser("reindex", help="rebuild the index for the whole database")
    for cmd in ("read", "edit", "delete"):
        s = sub.add_parser(cmd, help={"read": "show original by ID", "edit": "patch from stdin",
                                     "delete": "remove by ID"}[cmd])
        s.add_argument("id", type=int)
        if cmd == "read":
            s.add_argument("--around", type=int, default=0)
    s = sub.add_parser("search", help="find recent excerpts, whitespace means AND")
    s.add_argument("query")
    s.add_argument("--role", choices=("user", "assistant", "both"), default="both")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--budget", type=int, default=1200, help="maximum output characters incl. JSON and LF")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--rank", action="store_true", help="rank all matches by BM25 instead of recency")
    mode.add_argument("--scan", action="store_true", help="literal substring scan, newest first")
    args = p.parse_args()
    os.umask(0o077)
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        dispatch(args)
    except (sqlite3.Error, OSError, ValueError) as e:
        hint = " (use Python with SQLite FTS5 enabled)" if "no such module: fts5" in str(e) else ""
        p.exit(1, f"recall: {e}{hint}\\n")


if __name__ == "__main__":
    main()
