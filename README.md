# Agent Chat Recall

**Give an AI agent a searchable conversation log with a single Python file.**

[简体中文](README.zh-CN.md) · [Agent skill](SKILL.md) · [Benchmarks](BENCHMARKS.md) · MIT

Find the exact words a user wrote thousands of turns ago. Search returns small excerpts with local IDs. Read one original exchange only when needed. Works offline, with no pip packages, embeddings, account, server or network requests.

## Try it on Linux

Use Python 3.10+ with the standard `sqlite3` module and SQLite FTS5. Tested on Linux with Python 3.12 and 3.13. Only [recall.py](recall.py) is required at runtime.

```sh
git clone https://github.com/EricinUNSW/agent-chat-recall.git
cd agent-chat-recall
export RECALL_THREAD=demo
printf '%s\n' '{"key":"demo-1","user":"What did we name the boat?","assistant":"海燕号"}' | python3 recall.py add
python3 recall.py search boat --role user
python3 recall.py search 海燕 --budget 400
python3 recall.py read 1
```

On a fresh database the first ID is 1. Otherwise use the ID printed by `add` or `search`. A search hit looks like this:

```json
{"id":1,"role":"assistant","excerpt":"海燕号"}
```

## Use it with an agent

Give your agent [SKILL.md](SKILL.md) and the script in the same folder. In a host with skill discovery, place both in its `agent-chat-recall/` skill folder. Otherwise tell the agent to read the instructions, set a stable database path and thread name, and enable logging for the conversations you choose.

The tool only records what the agent or host sends to it. It cannot see a browser, intercept a response stream, or guarantee a tool call after each reply. A pre-send draft can differ from the delivered message. A host with a post-response hook can send the finalized turn directly.

## Commands

Global options come **before** the command: `python3 recall.py --db /private/log.db --thread design search "port"`. Their environment equivalents are `RECALL_DB` and `RECALL_THREAD`. The default thread is `default`.

| Command | Behavior |
|---|---|
| `add` | Read a UTF-8 JSON object on stdin with string fields `user`, `assistant` and optional `key`. At least one text must be nonempty. |
| `search "red boat"` | Require both terms in the same turn, newest inserted first. Use `--role user` or `--role assistant` to restrict the search. |
| `search boat --rank` | Score all matches with BM25. Useful when recent results hide older matches. |
| `search '++' --scan` | Slower literal substring matching, newest first. Supports partial words and punctuation. |
| `read 7 --around 1` | Return the full exchange and one neighbor on each side within this thread. |
| `edit 7` | Replace one or both text fields from a JSON object on stdin. The index updates in the same transaction. |
| `delete 7` | Remove the local turn and its index entry without prompting. |
| `export` / `import` | Stream one thread as UTF-8 JSON Lines on stdout / stdin. A malformed import rolls back the batch. |
| `reindex` | Rebuild the full database's search index from saved turns. |

Use `search --limit 5 --budget 1200` to control output (defaults shown). The budget counts Unicode characters including JSON and newlines, **not tokens**. Each hit shows a single excerpt of up to 240 characters; a multi-term match can span both roles. No matches produce empty stdout. Other errors return nonzero. Full reads and exports are unbounded.

Search normalizes Unicode with NFKC and case folding. FTS5 indexes Han characters individually and matches contiguous token phrases, so two-character searches work. English terms match tokens. Punctuation can act as a separator; use `--scan` for literal text. No semantic matching or translation. Original strings stay intact.

## Storage and moving between sandboxes

The default database is `$XDG_DATA_HOME/agent-chat-recall/history.db` or `~/.local/share/agent-chat-recall/history.db`. Use a persistent private folder when possible. Keep each user's database separate. Thread filters are for organization only. The tool stores unencrypted data; deletion does not securely wipe disk pages or external copies.

```sh
umask 077
python3 recall.py export > "$HOME/demo.jsonl"
python3 recall.py --db "$HOME/restored.db" import < "$HOME/demo.jsonl"
python3 recall.py --db "$HOME/restored.db" search boat
```

Set the same thread on both ends. Transfer the JSONL privately before a temporary sandbox expires. Cloning the repository transfers only code. Import assigns new database-local IDs in input order and preserves timestamps and keys. A retry with the same key and text in a thread returns the existing ID. A conflicting key fails. Unkeyed turns will duplicate on reimport. Restoring old exports can bring deleted content back.

## Verify

```sh
python3 -m unittest -v
python3 benchmark.py 10000
```

If SQLite reports `no such module: fts5`, use a Python build linked to SQLite with FTS5 enabled. See [benchmark details](BENCHMARKS.md) for the full million-turn run.
