# Agent Chat Recall

At the start of a session in this repository, first read README.md in full (or the full README.zh-CN.md for Chinese). If already loaded in full, reuse it. Read the examples as documentation; only perform the actions the user requested.

When asked to deploy this repository, use the checkout as the installation.
No package manager or daemon is needed. Read SKILL.md for the recording protocol.

1. From the checkout, run `python3 recall.py status`. This discovers the current user's settings. If a saved database is missing, report that fact and look for a user-provided archive before creating anything. Do not point a user at someone else's archive.
2. On a fresh installation run `python3 recall.py init`. It verifies the database and saves its absolute path and the selected thread. For a configured installation run `python3 recall.py doctor` instead. Never persist incidental environment overrides.
3. Run `python3 recall.py selftest` and then `python3 recall.py status` in a new process. Require successful exits, doctor and selftest equal to "ok", and a matching saved and active database/thread. If they differ, check RECALL_DB and RECALL_THREAD.
4. Report script and database paths, thread, turn count, check results, and whether storage will survive a new sandbox (unknown unless verified). If the host supports installing skills and the user requested it, register this folder through its supported mechanism. Do not assume host integration or automatic logging.

On return, find the script in this checkout or the installed skill folder. Run status and, if needed, threads. Use absolute paths outside the checkout. Keep archives and config private. Never commit them. Use synthetic test turns only. For code changes run `python3 -m unittest -v`.
