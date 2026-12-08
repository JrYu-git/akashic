# 追加到项目的 AGENTS.md / CLAUDE.md / .cursorrules 末尾

## 会话流水（每轮必做）

**每处理完一条用户消息，就往本会话的流水文件追加一条。不是等对话结束才做。**

### 文件位置

```bash
# 有会话 ID 环境变量就用它，否则按日期
SID="${DSH_SESSION_ID:-${SESSION_ID:-$(date +%Y%m%d)}}"
mkdir -p session-notes/_流水
echo "## $(date +%H:%M) · 这轮在干什么" >> "session-notes/_流水/${SID}.md"
```

或者用脚本：

```bash
python akashic.py log "做了什么、结论是什么"
```

### 一条记录的样子

```markdown
## 14:32 · 这轮在干什么，一句话

- 做了什么：改了哪个文件 / 跑了什么命令，带路径
- 结论/产物：新得出来的东西，带证据
- 坑：症状 + 根因；没踩写「无」
```

### 规则

1. **每条用户消息都要落一条**；纯确认（"好"、"继续"）写一行即可：
   `## 14:35 · 确认继续 · 无新增结论`
2. **宁可一行，不要跳过**——跳过就断了流水，事后分不清"没发生"和"忘了记"
3. **什么算值得记**：产出或改动了文件 / 得出之前不知道的结论 / 踩坑或解决坑 /
   做了选择（尤其否决了某个方案）/ **用户纠正了你（这类最值钱）**
4. **不写**：复述需求、"我学到了"这类空话、为凑字数的扩写

### 对话结束时

把流水整理成正式沉淀文件 `YYYY-MM-DD-主题.md`（七节结构见 SPEC.md），
并在 `INDEX.md` 追加一行。流水文件保留，不删。

## 听到什么就做什么（自然语言 → 命令）

用户不会记命令，只会说人话。按这张表转：

| 用户说 | 你跑 |
|---|---|
| 「记一下 …」「记一笔」「写进流水」 | `python akashic.py log "…"` |
| 「写份总结」「沉淀一下」 | 按七节写一份 `YYYY-MM-DD-主题.md` |
| 「更新索引」 | `python akashic.py index` |
| 「有什么新的」「扫一眼」 | `python akashic.py scan -v` |
| 「丢了什么想法」「翻翻想法库」 | `python akashic.py idea --review` |
| 「这个想法排期 / 做完了 / 不做了」 | `--schedule N` / `--done N` / `--drop N` |
| 「哪些能合成一个项目」 | `python akashic.py idea --cluster` |
| 「有没有偷懒没记」 | `python akashic.py reconcile --sessions ~/.dsh/sessions` |
| 「有什么能复用的东西」 | `python akashic.py assets --dir <项目>` |

规矩：**不要让用户记命令，也不要让他复制粘贴路径**。你自己跑，只回报结果（一句话 + 关键数字）。