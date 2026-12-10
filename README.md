# akashic

> *Akashic records* — the mythical ledger of everything that ever happened.

**Turn every AI conversation into a file the next session can pick up.**

Zero dependencies. Zero network. Plain Markdown on your own disk.

<sub>[English](README.en.md) · [完整手册](GUIDE.md) · [规范](SPEC.md) · [版本记录](VERSIONS.md)</sub>

---

> **阿卡夏记录**：传说中记载宇宙一切事件的那本账。对话会消失，但发生过的事不该消失。
>
> 踩过的坑、试出来的结论、做出来的东西，不该跟着聊天记录一起消失。这个项目只做一件事：
> 把一次对话压缩成一份**下一个会话能直接接手**的文件。
>
> 不联网、不上传、不装依赖。

---

> 想从零搭一遍？看 [完整手册 GUIDE.md](GUIDE.md)（16 节，含验收清单和 8 个坑）。

## 让别人（或另一台电脑）一键部署

`templates/部署提示词.md` 是一段可以直接贴给 AI 的提示词：它会探测环境、装核心、
把规则接到工作区根、按平台决定装不装面板和桌面小窗，最后跑一遍验收并汇报。

适合「换新电脑」或「让朋友的机器也跑起来」——你不需要解释，直接把那段贴过去。

## 30 秒体验

把下面这段贴到任意 AI 对话里（ChatGPT / Claude / DeepSeek / 任何），它会给你写一份文件：

```text
对话结束前，请把这次对话写成一份 Markdown 文件，结构如下：

## 一、这段对话解决了什么
3–6 句，脱离上下文也能读懂。不写"用户要求…然后我…"。

## 二、可复用的产物
表格：产物 | 位置 | 怎么用 | 验证状态。位置必须是真实路径。

## 三、关键决策与理由
表格：决策 | 备选方案 | 为什么这么选。
必须包含被否决的方案和否决原因。

## 四、踩过的坑
每条写四段：症状 / 根因 / 解法 / 提前识别（下次怎么快速发现）。
只写"后来解决了"而没写根因的，不算。

## 五、验证过的事实
一条一条列，每条带出处（命令输出、文件路径、数值）。没核实过的写"未核实"。

## 六、可复用的规则 / 话术 / 提示词
能直接抄走用的句子、清单、模板。

## 七、没做完的 / 下次接手先看这里
带路径的待办清单。
```

就这样，你会得到一份文件。剩下的都是锦上添花。

---

## 产出长什么样

```markdown
## 四、踩过的坑

### 坑 1：删除脚本"执行成功"但一个文件都没删

- **症状**：日志里 `OK` 打印正常，复查发现文件全在
- **根因**：函数命名为 `Kill`，而 `Kill` 是 `Stop-Process` 的别名；
             别名优先级高于函数，调用时静默失败
- **解法**：改名成不会被劫持的形式，并直接调 `Remove-Item -LiteralPath`
- **提前识别**：自定义函数名先 `Get-Command <名字>` 查一遍有没有同名别名
```

四段齐了，下一个人（或者三个月后的你）才能真的避开它。

---

## 为什么是这七节

| 节 | 防的是什么 |
|---|---|
| 一、解决了什么 | 半年后自己看不懂 |
| 二、可复用的产物 | 做出来的东西找不到 |
| 三、决策与理由 | **忘了当初为什么没那么做**，于是又试一遍 |
| 四、踩过的坑 | 同一个坑踩第二次 |
| 五、验证过的事实 | 重新摸索机器参数、版本、接口行为 |
| 六、可复用的规则 | 每次都要重新想一遍怎么问 |
| 七、没做完的 | 接手时不知道从哪开始 |

第三节和第四节是核心。**"被否决的方案"和"坑的根因"是任何总结模板里最容易被省略、又最值钱的部分。**

---

## 进阶：命令行

如果一段对话里来回几十轮，手写太麻烦，用脚本记账：

```bash
python akashic.py init                  # 建目录（默认 ./session-notes）
python akashic.py log "改了什么，结论是什么"
python akashic.py scan                  # 找出上次扫描后有变化的文件
python akashic.py index                 # 重建 INDEX.md
python akashic.py assets --dir D:/Projects   # 扫出可复用的『具体内容』
python akashic.py reconcile --sessions ~/.dsh/sessions   # 对账：该记几条 vs 实际几条
python akashic.py idea "一个想法" --tag 杂项      # 丢进想法收件箱，改天再决定
```

`akashic.py` 是单文件、纯标准库、Python 3.8+，不动网络。

`log` 会按环境变量自动分会话（`SESSION_ID` / `DSH_SESSION_ID` / `CLAUDE_SESSION_ID` / `TERM_SESSION_ID`），没有就按当天。

---

## 进阶：让它自动发生

不同工具认不同的约定文件，把 `templates/AGENTS-片段.md` 的内容贴进去就行：

| 工具 | 放哪 |
|---|---|
| Claude Code | `CLAUDE.md` 或 `AGENTS.md` |
| Codex / DSH | `AGENTS.md` |
| Cursor | `.cursorrules` |

内容只有一条规则：**每处理完一条用户消息，就往流水文件追加一条**，哪怕只写一行。

---


## 桌面小窗（可选，Windows）

想法攒在脑子里会丢，命令行又懒得开。desk_idea.py 把它放到桌面上：

`ash
python desk_idea.py --dir ./session-notes
`

- 贴着屏幕右下角，**永远在所有窗口下面**，不挡东西
- Win+D 回桌面就看见，点一下直接打字，Enter 存进同一个想法库
- Win+Alt+I 随时唤起，不用先切桌面
- 支持 #标签，自动解析

它只是输入面板，数据仍然写 _想法.jsonl，和命令行共用一份。

开机自启：把下面存成 %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\akashic-idea.vbs 即可静默启动。

`bs
CreateObject("WScript.Shell").Run "pythonw ""D:\path\to\akashic\desk_idea.py"" --dir ""D:\path\to\notes""", 0, False
`

## 不想让它读的东西：`.akashicignore`

有些工作区、有些对话不该被碰到——测试环境、客户资料、还没公开的东西。

在笔记目录根放一个 `.akashicignore`：

```
# 整个工作区，不读也不写
D:/work/客户项目/**
D:/Projects/_内部测试/**

# 笔记目录内的路径
/secrets/**
未公开/**

# 某个对话：按会话号前缀
sid:2c6fd5b0
```

生效范围：

| 命令 | 行为 |
|---|---|
| `scan` `index` `assets` | 跳过命中项 |
| `reconcile` | 跳过该会话，**不计入缺口** |
| `log` `idea` | 命中就拒绝写入 |
| 发给外部服务（Agnes 等） | **发送前再查一次，命中就中止** |

查看当前规则：

```bash
python akashic.py ignore
python akashic.py ignore --add "D:/work/客户/**"
```


## 面板：一份界面，两种模式

```bash
python panel.py report      # 生成 report.html，双击就能看
python panel.py serve       # 起本地服务，页面变成可编辑
```

同一份 HTML：

| 模式 | 怎么来 | 能力 |
|---|---|---|
| 静态快照 | `report` 把数据内嵌进文件 | 离线可看、可发给别人、可存档 |
| 在线 | `serve` 用 localhost 提供 | 自动刷新，能改排除清单 |

页面检测 `/api/state` 能不能访问，能就切成在线，不能就退化成静态。**不用维护两套前端。**

面板里能做的事：

- 一眼看到：沉淀数 / 流水数 / 想法数 / 对账缺口
- 最近活动、想法列表、最近的沉淀
- **会话列表 + 一键排除**：不用记会话号，点一下就把那个对话加进 `.akashicignore`
- 排除清单直接增删，改动立刻写回文件
- **点一条沉淀，直接在文件夹里定位到那个 `.md`**（Windows 资源管理器选中 / macOS 访达）
  只允许笔记目录内的文件，越界路径会被拒绝

`serve` 只监听 `127.0.0.1`，不对外。

## 不做的事

- ❌ 不连任何 API
- ❌ 不上传任何内容
- ❌ 不依赖任何第三方库
- ❌ 不读你的聊天记录（读不到，也不需要）

它只是一套**文件约定 + 一个记账脚本**。你可以只用模板，把它删了也不影响你已有的笔记。

---

## 目录结构

```
session-notes/
├─ INDEX.md                所有沉淀文件的索引
├─ 2026-01-15-主题.md       沉淀文件（七节结构）
├─ _流水/
│  └─ <会话>.md            每轮的流水记录
└─ .akashic/
   └─ scan-state.json      scan 的状态（文件 sha256）
```

---

## 许可

MIT。
