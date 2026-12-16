import concurrent.futures
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import recall


class RecallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "history.db"

    def cli(self, *args, data=None, ok=True, db=None, thread="alpha"):
        cmd = [sys.executable, "-I", "-S", recall.__file__, "--db", str(db or self.path),
               "--thread", thread, *map(str, args)]
        raw = data if isinstance(data, str) else json.dumps(data)
        p = subprocess.run(cmd, input=raw, capture_output=True, encoding="utf-8",
                           cwd=self.dir, timeout=30, env=dict(os.environ, XDG_CONFIG_HOME=str(self.dir)))
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p.stdout

    def put(self, u, a="", **kw):
        return json.loads(self.cli("add", data=dict(user=u, assistant=a), **kw))["id"]

    def test_original_text_and_json(self):
        body = 'line\n"\\\t 🏞️\r\n### user\n$(echo example) \x00'
        i = self.put(body, "好")
        self.assertEqual(json.loads(self.cli("read", i))["user"], body)
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)

    def test_chinese_short_phrase_and_mixed(self):
        self.put("南京的夜市 AI2027", "OK")
        self.assertIn("南京", self.cli("search", "南京"))
        self.assertIn("南京", self.cli("search", "京"))
        self.assertIn("南京", self.cli("search", "夜市 ai2027"))
        self.assertFalse(self.cli("search", "南京夜市"))
        self.assertIn("南京", self.cli("search", "南京 夜市"))

    def test_search_operators_and_literal(self):
        self.put('OR "alpha" case-study C++ 北方', 'fox')
        self.assertTrue(self.cli("search", '"alpha"'))
        self.assertTrue(self.cli("search", "OR"))
        self.assertFalse(self.cli("search", "alpha OR missing"))
        self.assertTrue(self.cli("search", "++", "--scan"))
        self.assertFalse(self.cli("search", "lpha"))
        self.assertTrue(self.cli("search", "lpha", "--scan"))
        self.cli("search", "++", ok=False)
        self.cli("search", "   ", ok=False)

    def test_role_and_scope(self):
        i = self.put("白鹭", "heron")
        self.put("heron", "else", thread="beta")
        self.assertFalse(self.cli("search", "heron", "--role", "user"))
        self.assertTrue(self.cli("search", "heron", "--role", "assistant"))
        self.assertTrue(self.cli("search", "白鹭 heron"))
        self.assertFalse(self.cli("search", "白鹭", thread="beta"))
        self.cli("read", i, thread="beta", ok=False)
        self.cli("delete", i, thread="beta", ok=False)
        self.assertNotIn("else", self.cli("export"))

    def test_neighbors_across_gaps(self):
        a = self.put("first")
        self.put("secret", thread="beta")
        b = self.put("middle")
        c = self.put("third")
        self.put("fourth")
        ids = [json.loads(line)["id"] for line in self.cli("read", b, "--around", 1).splitlines()]
        self.assertEqual(ids, [a, b, c])

    def test_retry_and_key_conflict(self):
        d = {"key": "remote-id", "user": "once", "assistant": "yes"}
        a = self.cli("add", data=d)
        self.assertEqual(a, self.cli("add", data=d))
        self.cli("add", data=dict(d, user="new"), ok=False)
        self.assertEqual(len(self.cli("export").splitlines()), 1)
        self.cli("add", data=d, thread="beta")

    def test_rollback(self):
        self.cli("import", data='{"user":"one","assistant":""}\nBAD\n', ok=False)
        self.assertFalse(self.cli("export"))
        self.assertFalse(self.cli("search", "one"))
        self.cli("add", data={"user": 7, "assistant": ""}, ok=False)
        self.cli("add", data={"user": "", "assistant": "", "key": ""}, ok=False)

    def test_edit_delete_and_index(self):
        i = self.put("earlier", "keep")
        self.cli("edit", i, data={"user": "later"})
        self.cli("edit", i, data={"user": None}, ok=False)
        self.cli("edit", i, data="null", ok=False)
        self.cli("reindex")
        self.assertFalse(self.cli("search", "earlier"))
        self.assertTrue(self.cli("search", "later"))
        self.assertIn("keep", self.cli("read", i))
        self.cli("delete", i)
        self.assertFalse(self.cli("search", "later"))
        self.assertFalse(self.cli("export"))
        self.assertGreater(self.put("new"), i)

    def test_export_import(self):
        self.put("一句\n两行", "source")
        data = self.cli("export")
        dest = self.dir / "restored.db"
        self.cli("import", db=dest, data=data)
        self.assertEqual(data, self.cli("export", db=dest))
        self.assertTrue(self.cli("search", "两行", db=dest))
        self.cli("import", data=data, thread="beta", ok=False)

    def test_bounded_excerpt_in_long_message(self):
        self.put("ß" * 10000 + "紫藤" + "\n" * 5000)
        out = self.cli("search", "紫藤", "--budget", 110)
        self.assertLessEqual(len(out), 110)
        self.assertIn("紫藤", json.loads(out)["excerpt"])
        self.cli("search", "紫藤", "--budget", 1, ok=False)

    def test_ranking_and_limit(self):
        best = self.put("fox fox fox")
        newest = self.put("fox " + "word " * 100)
        self.assertEqual(json.loads(self.cli("search", "fox", "--limit", 1))["id"], newest)
        self.assertEqual(json.loads(self.cli("search", "fox", "--rank", "--limit", 1))["id"], best)

    def test_parallel_writers(self):
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            ids = list(pool.map(self.put, [f"thread {i}" for i in range(12)]))
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual(len(self.cli("search", "thread", "--limit", 20).splitlines()), 12)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            db.execute("INSERT INTO terms(terms) VALUES('integrity-check')")


class DeploymentTest(unittest.TestCase):
    """Every CLI invocation starts in a fresh process without shell state."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "RECALL_"))}
        self.env.update(HOME=tmp.name, USERPROFILE=tmp.name)

    def call(self, *args, data="", ok=True, cwd=None, **env):
        result = subprocess.run([sys.executable, "-I", "-S", recall.__file__, *map(str, args)],
                                cwd=cwd or self.home, env=dict(self.env, **env), input=data,
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_blank_install_and_rerun(self):
        info = self.call("status")[0]
        self.assertFalse(info["exists"])
        self.call("doctor", ok=False)
        self.assertFalse(Path(info["db"]).exists())
        self.assertTrue(self.call("init")[0]["initialized"])
        self.call("add", data='{"user":"留存","assistant":"yes"}')
        self.assertEqual(self.call("init")[0]["turns"], 1)
        self.assertEqual(self.call("doctor")[0]["doctor"], "ok")
        self.assertEqual(self.call("status")[0]["turns"], 1)
        if os.name == "posix":
            self.assertEqual(Path(info["config"]).stat().st_mode & 0o077, 0)

    def test_path_scope_and_overrides(self):
        self.call("--db", "logs with spaces/私有.db", "--thread", "alpha", "init")
        self.call("add", data='{"user":"船","assistant":"yes"}')
        new_cwd = self.home / "different"
        new_cwd.mkdir()
        self.assertEqual(self.call("search", "船", cwd=new_cwd)[0]["id"], 1)
        self.assertEqual(self.call("status", RECALL_THREAD="beta")[0]["thread"], "beta")
        self.assertEqual(self.call("--thread", "gamma", "status", RECALL_THREAD="beta")[0]["thread"], "gamma")
        self.assertEqual(self.call("--db", "other.db", "status")[0]["thread"], "default")
        self.assertEqual(self.call("status")[0]["thread"], "alpha")
        self.call("--thread", "beta", "init")
        self.call("add", data='{"user":"火车","assistant":"yes"}')
        self.assertEqual(self.call("threads"), [{"thread":"alpha","turns":1,"active":False},
                                                 {"thread":"beta","turns":1,"active":True}])
        self.assertFalse(self.call("search", "船"))
        self.assertTrue(self.call("--thread", "alpha", "search", "船"))

    def test_missing_saved_db_fails_closed(self):
        path = Path(self.call("init")[0]["db"])
        path.rename(self.home / "backup.db")
        self.assertFalse(self.call("status")[0]["exists"])
        self.call("init", ok=False)
        self.call("add", data='{"user":"x","assistant":""}', ok=False)
        self.call("search", "x", ok=False)
        self.assertFalse(path.exists())
        self.assertTrue(self.call("--db", "backup.db", "init")[0]["exists"])

    def test_xdg_and_isolated_selftest(self):
        env = dict(XDG_CONFIG_HOME=str(self.home/"cfg"), XDG_DATA_HOME=str(self.home/"data"))
        info = self.call("init", RECALL_THREAD="a", **env)[0]
        self.assertTrue(Path(info["db"]).is_relative_to(self.home / "data"))
        self.assertTrue(Path(info["config"]).is_relative_to(self.home / "cfg"))
        self.assertEqual(self.call("selftest", RECALL_DB=info["db"], **env)[0]["selftest"], "ok")
        self.assertEqual(self.call("threads", **env), [])
        self.assertEqual(self.call("status", **env)[0]["thread"], "a")
        self.assertFalse(self.call("status")[0]["exists"])

    def test_doctor_and_repair(self):
        path = self.call("init")[0]["db"]
        self.call("add", data='{"user":"needle","assistant":""}')
        with sqlite3.connect(path) as db:
            db.execute("DELETE FROM terms")
        self.call("doctor", ok=False)
        self.call("reindex")
        self.assertTrue(self.call("doctor")[0]["fts5"])
        self.assertEqual(self.call("search","needle")[0]["id"], 1)

    def test_failed_init_preserves_settings(self):
        info = self.call("init")[0]
        with sqlite3.connect(self.home / "other.db") as db:
            db.execute("CREATE TABLE unrelated(x)")
        self.call("--db", "other.db", "init", ok=False)
        self.assertEqual(self.call("status")[0]["saved"], info["saved"])
        Path(info["config"]).write_text("{}", encoding="utf-8")
        self.call("init", ok=False)
        self.assertEqual(Path(info["config"]).read_text(), "{}")


if __name__ == "__main__":
    unittest.main()
