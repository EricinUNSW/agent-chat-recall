# Agent Chat Recall

让 AI 用一个 Python 文件保存对话。平时只取几段命中关键词的摘录，确认有用后才读原文，少往上下文里塞整段历史。

[English](README.md) · [Agent 使用说明](SKILL.md) · [实测报告](BENCHMARKS.md) · MIT

## Linux 上直接试

只需 [recall.py](recall.py)。使用 Python 3.10+，自带的 SQLite 需支持 FTS5。已在 Linux 的 Python 3.12 和 3.13 下测试。无需 pip 安装、联网、模型 API 或后台服务。

```sh
git clone https://github.com/EricinUNSW/agent-chat-recall.git
cd agent-chat-recall
export RECALL_THREAD=demo
printf '%s\n' '{"key":"demo-1","user":"这艘船最后起了什么名字？","assistant":"海燕号"}' | python3 recall.py add
python3 recall.py search 起了 --role user
python3 recall.py search 海燕 --budget 400
python3 recall.py read 1
```

首次写入空库会得到编号 1。已有记录时，换成 `add` 或 `search` 返回的编号。中文和英文示例请分开用，若在同一个库中尝试，请给第二个示例换一个线程名。

## 交给 Agent

把 `SKILL.md` 和 `recall.py` 放在同一目录，供支持技能的宿主加载。也可以直接让 Agent 阅读说明。比如：

> 请使用这个目录的 SKILL.md 管理本项目的对话，把 RECALL_THREAD 设为 design。只记录我授权的对话。查历史时优先检索我的原话，再按编号读回相关轮次。

脚本只保存收到的内容。宿主如果能在回复发送后调用脚本，就可以记录最终文本。只有 Agent 主动调用时，可能漏记。发送前保存的草稿也可能与实际回复不同。它无法自行读取聊天网页。

## 常用操作

所有命令前面加 `python3 recall.py`。全局参数放在子命令之前，如 `python3 recall.py --db /private/log.db --thread design search "日程"`。也可以设置环境变量 `RECALL_DB` 和 `RECALL_THREAD`，默认线程名为 `default`。

| 命令 | 用途 |
|---|---|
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

```sh
umask 077
python3 recall.py export > "$HOME/demo.jsonl"
python3 recall.py --db "$HOME/restored.db" import < "$HOME/demo.jsonl"
python3 recall.py --db "$HOME/restored.db" search 海燕
```

两端需设置相同线程名。导入时保留时间和键，按顺序分配新的本地编号。同线程同键同内容的重试会返回已有编号，内容不同则报错。无键记录重复导入会重复写入。

数据库与导出文件均未加密。不同用户应分库，线程名仅用于筛选。删除不会安全擦除磁盘残留或已有备份，旧备份重新导入可能恢复已删内容。请勿把真实档案提交到公开仓库。

## 自测

```sh
python3 -m unittest -v
python3 benchmark.py 10000
```

如遇 `no such module: fts5`，请使用链接了支持 FTS5 的 SQLite 的 Python 版本。完整百万轮复现命令见[实测报告](BENCHMARKS.md)。
