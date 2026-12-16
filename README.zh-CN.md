# Agent Chat Recall

**“这是我提的要求，还是 AI 给的建议？”**

一个 Python 文件就能按发言人搜索已保存的对话。先看几行摘录，再按编号读回原话和前后文。支持中文，离线运行，无需第三方包。

[English](README.md) · [Agent 使用说明](SKILL.md) · [实测报告](BENCHMARKS.md) · MIT

## 让 Agent 自己安装

> 请先完整阅读 https://github.com/EricinUNSW/agent-chat-recall 的中文 README，再按仓库说明安装并验证。报告实际数据库路径、线程和自检结果，先别记录真实对话。

Agent 请读完本页，再读 [AGENTS.md](AGENTS.md) 和 [SKILL.md](SKILL.md)。优先使用私有持久目录。克隆遇到证书错误时见[证书排查](#证书排查)。无法使用 Git 时，可通过 GitHub 连接器或源码压缩包取得同一版本的本页、`recall.py`、`AGENTS.md` 和 `SKILL.md`，在该目录执行下面的 Python 命令。

## Linux 首次部署

运行时只需 [recall.py](recall.py)。使用 Python 3.10+，SQLite 需支持 FTS5。无需安装第三方包或常驻服务。以下命令适用于没有旧配置和环境变量覆盖的新用户。再次使用时先运行 `status`，无需重复克隆或初始化。

```sh
git clone https://github.com/EricinUNSW/agent-chat-recall.git
cd agent-chat-recall
python3 recall.py status
python3 recall.py init
python3 recall.py doctor
python3 recall.py selftest
python3 recall.py status
```

全部命令正常退出，`doctor` 与 `selftest` 都返回 `"ok"`，最后的 `status` 显示 `exists: true` 且实际数据库路径和线程与保存值一致，表示部署通过。新库应为零条。自检使用临时目录和随机双语问答，在不同进程里验证写入、去重、检索、读回、导出和恢复，结束后自动清理。

### 试一试：谁先提出了云同步？

在独立临时库里写入两轮模拟对话，再分别搜索双方的发言。

```sh
(
set -e
demo=$(mktemp -d)
export RECALL_DB="$demo/demo.db" RECALL_THREAD=demo
printf '%s\n' '{"user":"草稿怎么存？","assistant":"我建议用云同步。"}' | python3 recall.py add
printf '%s\n' '{"user":"不要云同步，草稿只存本地。","assistant":"明白。"}' | python3 recall.py add
python3 recall.py search "云同步" --role user
python3 recall.py search "云同步" --role assistant
python3 recall.py read 2 --around 1
)
```

用户搜索命中第 2 轮，助手搜索命中第 1 轮。读回两轮可见，助手提出了云同步，用户明确拒绝。示例只在子 Shell 中切换数据库，不会改动已保存的配置。

脚本只保存收到的内容。宿主如果能在回复发送后调用脚本，就可以记录最终文本。只有 Agent 主动调用时，可能漏记。发送前保存的草稿也可能与实际回复不同。它无法自行读取聊天网页。

## 常用操作

所有命令前面加 `python3 recall.py`。全局参数放在子命令之前，如 `python3 recall.py --db /private/log.db --thread design search "日程"`。也可以设置环境变量 `RECALL_DB` 和 `RECALL_THREAD`，初始线程名为 `default`。

要让新终端记住一个线程，执行一次 `python3 recall.py --thread design init`，换终端后直接用 `python3 recall.py status` 验证。只临时查询则用 `python3 recall.py --thread design search 日程`。

仅 `init` 保存设置。优先级从高到低为命令行参数、环境变量、已保存的配置、内置默认值。配置放在 `$XDG_CONFIG_HOME/agent-chat-recall/config.json`，默认是 `~/.config/agent-chat-recall/config.json`。换库时未指定线程则使用 `default`。同一系统用户共享一份默认设置，并行处理多个项目时请显式指定库和线程。发现已保存的数据库消失时会阻止误建空库。请先恢复原文件，确实要新建时再使用 `--db 路径 init`。

| 命令 | 用途 |
|---|---|
| `init` | 建库或检查现有库，原子保存绝对路径和线程。重复初始化保留已有记录。 |
| `doctor` | 检查 SQLite、写事务、FTS5 索引完整性和记录数。大库检查可能耗时。 |
| `status` | 显示脚本、数据库、配置、当前线程与记录数。路径缺失时不会建空库。 |
| `threads` | 列出有记录的线程和轮数。 |
| `selftest` | 用临时库和多个独立进程验证核心流程。 |
| `add` | 从标准输入接收 JSON 对象，含 `user`、`assistant` 两个字符串，至少一个非空。可选 `key` 用于防止重复写入。 |
| `search "日程 北京"` | 同一轮内两个词都要出现，按写入顺序从新到旧。可加 `--role user` 或 `--role assistant`。 |
| `search 日程 --rank` | 用 BM25 对全部命中项排序，常见词可能较慢。 |
| `search '++' --scan` | 按子串扫描，可查标点和英文单词片段。 |
| `read 7 --around 1` | 读原文，带上同一线程前后各一轮。 |
| `edit 7` | 从标准输入接收如 `{"user":"修订后的问题"}` 的 JSON，同步更新索引。 |
| `delete 7` | 直接删除指定轮次和对应索引，不再确认。 |
| `export` / `import` | 用标准输出或输入迁移当前线程的 UTF-8 JSONL 纯文本。批量导入遇错整体回滚。 |
| `reindex` | 从全部线程的原文重建索引。 |

检索默认 `--limit 5 --budget 1200`。按 Unicode 字符数限制整个结果，含 JSON 和换行，不等同于模型的 token 数。每条展示一个角色最多 240 字的摘录，多词命中可能分布在双方发言中。没有结果时输出为空。读原文和导出没有长度限制。

索引对文本做 Unicode NFKC 规范化与大小写折叠，汉字逐字建索引，连续查询按词组匹配。英文默认按完整词查找。标点可能被忽略，查字面子串用 `--scan`。不做语义联想。原文单独保存。

## 跨沙箱保存

默认数据库位置为 `$XDG_DATA_HOME/agent-chat-recall/history.db`，未设置时在 `~/.local/share/agent-chat-recall/history.db`。尽量使用私有持久目录。临时沙箱应在销毁前导出并转移到安全位置，重新克隆代码无法找回数据。

下例假定 `default` 线程已有记录。请根据 `status` 替换实际线程名，跨环境时私下转移导出的 JSONL。

```sh
umask 077
backup=$(mktemp -d)
python3 recall.py export > "$backup/turns.jsonl" &&
python3 recall.py --db "$backup/restored.db" --thread default import < "$backup/turns.jsonl" &&
python3 recall.py --db "$backup/restored.db" threads
```

两端需设置相同线程名。导入时保留时间和键，按顺序分配新的本地编号。同线程同键同内容的重试会返回已有编号，内容不同则报错。无键记录重复导入会重复写入。

数据库与导出文件均未加密。不同用户应分库，线程名仅用于筛选。删除不会安全擦除磁盘残留或已有备份，旧备份重新导入可能恢复已删内容。请勿把真实档案提交到公开仓库。

确认恢复内容无误后，用 `python3 recall.py --db /private/restored.db --thread 线程名 init` 保存实际新位置。

## 证书排查

若 Git 报 `self-signed certificate in certificate chain`，先确认宿主是否使用受信任的 HTTPS 代理。仅当宿主明确提供可信的 CA 证书包、且 `SSL_CERT_FILE` 指向它时，才用下面的单次命令重试。它不会修改全局配置。

```sh
test -n "$SSL_CERT_FILE" && test -f "$SSL_CERT_FILE" && test -r "$SSL_CERT_FILE" &&
git -c http.sslCAInfo="$SSL_CERT_FILE" clone https://github.com/EricinUNSW/agent-chat-recall.git
```

保留 TLS 校验。不要信任来历不明的证书。仍失败时，使用上文的下载方式或联系环境管理员。

## 完整仓库自测

```sh
python3 -m unittest -v
python3 benchmark.py 10000
```

如遇 `no such module: fts5`，请使用链接了支持 FTS5 的 SQLite 的 Python 版本。完整百万轮复现命令见[实测报告](BENCHMARKS.md)。
