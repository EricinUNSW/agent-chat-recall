# Agent Chat Recall

**Give an AI agent a searchable conversation log with a single Python file.**

[简体中文](README.zh-CN.md) · [Agent skill](SKILL.md) · [Benchmarks](BENCHMARKS.md) · MIT

Find the exact words a user wrote thousands of turns ago. Search returns small excerpts with local IDs. Read one original exchange only when needed. Works offline, with no pip packages, embeddings, account, server or network requests.

## Give an agent the URL

> Install and verify https://github.com/EricinUNSW/agent-chat-recall for this project.

**Agents start here.** Read [AGENTS.md](AGENTS.md) and [SKILL.md](SKILL.md). Use a private checkout that survives restarts when available. If Git is unavailable, fetch `recall.py`, `AGENTS.md` and `SKILL.md` from this repository at the same revision using a GitHub connector or the source archive. Run the Python commands below from that folder.

## Fresh Linux installation

Python 3.10+ with SQLite FTS5. Only [recall.py](recall.py) is needed at runtime. This example assumes a fresh user profile with no environment overrides. On return, skip cloning and initialization. Check `status` first.

```sh
git clone https://github.com/EricinUNSW/agent-chat-recall.git
cd agent-chat-recall
python3 recall.py status
python3 recall.py init
python3 recall.py doctor
python3 recall.py selftest
python3 recall.py status
```

Success means `doctor` and `selftest` each report `"ok"`, all commands exit zero, and final `status` shows `exists: true` with the saved paths and thread in effect. An empty new archive should have zero turns. Selftest writes a random bilingual turn in a private temporary home, retries it, searches and reads from separate processes, exports and restores it, then cleans up.

### Try a conversation without changing the active archive

```sh
(
demo=$(mktemp -d)
export RECALL_DB="$demo/boat.db" RECALL_THREAD=marina
printf '%s\n' '{"key":"demo-1","user":"What did we name the boat?","assistant":"海燕号"}' | python3 recall.py add
python3 recall.py search boat --role user
python3 recall.py search 海燕 --budget 400
python3 recall.py read 1
python3 recall.py threads
)
```

Use the ID returned by add. In the fresh demo database it is 1. The subshell confines the overrides to the example. The temporary directory holds synthetic data only.

The tool only records what the agent or host sends to it. It cannot see a browser, intercept a response stream, or guarantee a tool call after each reply. A pre-send draft can differ from the delivered message. A host with a post-response hook can send the finalized turn directly.

## Commands

Global options come **before** the command: `python3 recall.py --db /private/log.db --thread design search "port"`. Their environment equivalents are `RECALL_DB` and `RECALL_THREAD`. Only `init` saves defaults. To resume a non-default thread across sessions run `python3 recall.py --thread design init` once. Run `python3 recall.py status` in another shell without setting any variables. For a one-off search use `python3 recall.py --thread design search port`.

Flags override environment variables, then saved settings in `$XDG_CONFIG_HOME/agent-chat-recall/config.json` (normally `~/.config/agent-chat-recall/config.json`). A different database starts on thread `default` unless specified. Defaults are per OS user. For concurrent projects use explicit paths and labels. A missing saved database blocks accidental recreation. Recover it, or intentionally select a new file with `--db PATH init`.

| Command | Behavior |
|---|---|
| `init` | Check or create a database and atomically save the absolute path and thread. Existing turns survive repeated setup. |
| `doctor` | Check SQLite, a write transaction, FTS5 integrity and matching row counts. May take time on large archives. |
| `status` | Show actual script, database, config, thread and count. Missing paths are reported without creating files. |
| `threads` | List nonempty threads and their turn counts. |
| `selftest` | Exercise a separate temporary archive across new processes. |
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

Example for the `default` thread with at least one turn. Substitute the actual thread from status. Move the export privately before the sandbox expires.

```sh
umask 077
backup=$(mktemp -d)
python3 recall.py export > "$backup/turns.jsonl" &&
python3 recall.py --db "$backup/restored.db" --thread default import < "$backup/turns.jsonl" &&
python3 recall.py --db "$backup/restored.db" threads
```

Set the same thread on both ends. Transfer the JSONL privately before a temporary sandbox expires. Cloning the repository transfers only code. Import assigns new database-local IDs in input order and preserves timestamps and keys. A retry with the same key and text in a thread returns the existing ID. A conflicting key fails. Unkeyed turns will duplicate on reimport. Restoring old exports can bring deleted content back.

After confirming the restored data, select it with `python3 recall.py --db /private/restored.db --thread NAME init`. Never publish the archive.

## Verify the full checkout

```sh
python3 -m unittest -v
python3 benchmark.py 10000
```

If SQLite reports `no such module: fts5`, use a Python build linked to SQLite with FTS5 enabled. See [benchmark details](BENCHMARKS.md) for the full million-turn run.
