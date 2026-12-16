# Retrieval benchmark / 检索实测

Run from the repository root, using only the standard library:

```sh
python3 benchmark.py 10000 100000 1000000 --repeat 3
```

Debian 13, x86-64, Python 3.12.16, SQLite 3.55.0. Each size gets a new temporary database. The deterministic generator in [benchmark.py](benchmark.py) inserts short bilingual turns into one thread in transactions of 5,000. Build time includes generating text, inserts and indexing. File size includes the original turns and search index. The temporary databases are removed after the run.

| Turns | Build | Size | Early turn, index | Early turn, scan | CLI incl. startup¹ |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.25 s | 3.65 MiB | 0.585 ms | 45.263 ms | 51.348 ms |
| 100,000 | 2.52 s | 38.81 MiB | 0.614 ms | 520.307 ms | 44.682 ms |
| 1,000,000 | 27.88 s | 379.14 MiB | 1.302 ms | 4,924.316 ms | 57.321 ms |

¹ Separate query: a new isolated Python process (`-I -S`) opens the database and returns five excerpts for 海盐焦糖. Other timings use an open connection. Each median follows one untimed-for-median first lookup. The OS cache is not flushed. “First” is the first lookup in this benchmark, not guaranteed cold disk.

## How to read the numbers

- Early lookup targets a unique user message 0.1% into the archive by its text, checking the exact expected ID. The absent query tests a miss.
- The four regular queries match approximately 1/997, 1/1231, 1/8 and all turns respectively. Each mode must return five excerpts containing the target. Overlap compares the default indexed results against a newest-first literal scan. It is a sanity check on this corpus, not a general relevance metric.
- Default FTS5 reads recent matches first. BM25 scores all matching candidates. A literal scan can win when all recent turns match, but must examine the entire thread for a miss. The search modes have different tokenization and ranking semantics.
- Characters include JSON and line breaks. These are not token counts. Longer exchanges, sparse threads, real user data and different hardware may change the results substantially.

## 中文解读

百万轮指单一线程内的一百万条短合成问答。目标在档案开头约千分之一处，按原文找回并校验编号。单独的 CLI 列用“海盐焦糖”查询，计入新进程启动、开库和返回五段摘录的时间。其余列用已经打开的数据库。每项先执行一次，再取三次的中位数，未清空系统缓存。

默认按写入顺序倒查索引，适合快速找回近期结果。高频词全量排序成本较高，按需加 `--rank`。查询很常见时，直接扫描最近几条也可能更快。命中重合度只反映这一组样本，不能推断真实资料的语义召回率。长文本和多线程档案应在实际数据上另测。

## Raw output

```text
Linux x86_64 3.12.16 3.55.0

10,000 turns | 0.25 s build | 3.65 MiB
query | first ms | median ms | BM25 ms | scan median ms | top-5 overlap | chars
海盐焦糖 | 0.713 | 0.130 | 0.219 | 21.824 | 5/5 | 315
lantern invoice | 0.287 | 0.092 | 0.150 | 28.096 | 5/5 | 393
库存 | 0.511 | 0.116 | 2.099 | 0.284 | 5/5 | 290
回执 | 0.263 | 0.119 | 11.935 | 0.107 | 5/5 | 391
early scan=False: 0.585 ms
early scan=True: 45.263 ms
absent scan=False: 0.025 ms
absent scan=True: 53.545 ms
integrity: ok
CLI incl. startup: 51.348 ms

100,000 turns | 2.52 s build | 38.81 MiB
query | first ms | median ms | BM25 ms | scan median ms | top-5 overlap | chars
海盐焦糖 | 0.516 | 0.165 | 0.561 | 25.805 | 5/5 | 325
lantern invoice | 1.165 | 0.146 | 0.450 | 30.968 | 5/5 | 404
库存 | 0.841 | 0.261 | 24.050 | 0.288 | 5/5 | 300
回执 | 0.453 | 0.198 | 139.766 | 0.134 | 5/5 | 406
early scan=False: 0.614 ms
early scan=True: 520.307 ms
absent scan=False: 0.034 ms
absent scan=True: 579.194 ms
integrity: ok
CLI incl. startup: 44.682 ms

1,000,000 turns | 27.88 s build | 379.14 MiB
query | first ms | median ms | BM25 ms | scan median ms | top-5 overlap | chars
海盐焦糖 | 0.872 | 0.289 | 4.923 | 21.253 | 5/5 | 335
lantern invoice | 0.446 | 0.142 | 3.206 | 29.491 | 5/5 | 414
库存 | 0.969 | 0.439 | 244.671 | 0.254 | 5/5 | 310
回执 | 0.566 | 0.242 | 1353.652 | 0.139 | 5/5 | 415
early scan=False: 1.302 ms
early scan=True: 4924.316 ms
absent scan=False: 0.034 ms
absent scan=True: 5416.967 ms
integrity: ok
CLI incl. startup: 57.321 ms
```
