# Matt Pocock skills：工作方式与本项目适配评估

研究日期：2026-12-26（初版 2026-11-08）。上游仓库 `mattpocock/skills` 复核时的远端 HEAD 为 [`688f28b1fffc493a91d0d92f4a41ec1a8a853194`](https://github.com/mattpocock/skills/tree/688f28b1fffc493a91d0d92f4a41ec1a8a853194)。本机 `~/.agents/skills/` 中 `grill-with-docs`、`grilling`、`ask-matt`、`to-spec`、`to-tickets`、`implement`、`implement-spec`、`wayfinder`、`domain-modeling`、`tdd`、`diagnosing-bugs`、`code-review`、`handoff`、`improve-codebase-architecture` 的 `SKILL.md` 与该版本逐字节相同；这只说明本机此时的文件一致，不保证其他机器或以后版本一致。以下链接固定该 commit，避免 `main` 漂移。

## 核心结论

- 上游 [README](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/README.md) 将 grill 视为防止需求错位的常用起点，建议每次改动都使用。它是一组可组合的小工具，不声称所有工作必须走一条不可分支的流水线。
- [`grill-with-docs`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/grill-with-docs/SKILL.md) 本身是包装器，调用 `grilling` 与 `domain-modeling`；前者要求用户参与决定，后者记录实际收敛出的领域语言和必要的 ADR。它不是“产出一份固定模板设计文档”的同义词。
- [`to-spec`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/to-spec/SKILL.md) 汇总现有对话与代码认知，而非再次访谈；不过它明确要求与用户核对测试 seam。这不是与“不访谈”矛盾，而是具体设计校验。
- [`to-tickets`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/to-tickets/SKILL.md) 可从对话、计划或 spec 开始，并不要求必有 spec；把工作切为可验证的纵向切片、声明真实阻塞关系，先请用户确认粒度和依赖，再发布票据。大范围机械重构有 expand–contract 例外。
- [`implement`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/implement/SKILL.md) 面向 spec 或票；有票引用时连同其 spec（如有）一起抓取并先报标题；尽可能在商定 seam 用 TDD、运行类型检查和测试；完成后先提交当前分支，再让 `code-review` 审阅本 session 全部 commit，并把修复叠在新 commit 上。上游文字并非“任意小改动都自动视作已有 spec”。
- [`code-review`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/code-review/SKILL.md) 从用户给定固定点审阅变更：diff 为 `git diff --merge-base <fixed-point>` 加未跟踪文件（`git ls-files --others --exclude-standard`），因此覆盖已提交、已暂存、未暂存与新文件；Standards 与 Spec 两轴由并行子代理报告，已移除 400 字报告上限。
- [`implement-spec`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/implement-spec/SKILL.md) 要求 spec 和关联票图：全部动手工作（含调试）委派给新上下文 subagent；每票一个新上下文、独立 worktree 的 implementer，以阻塞关系驱动 frontier 并发；集成分支合入后只做一次整体 `code-review` 并由单个新 implementer 修复；draft PR 标记 ready 前重写 PR body（保留 closing references）并把 `code-review` 报告评论到 PR。不是 coordinator 自行按固定顺序一票票重复完整 review。
- [`ask-matt`](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/ask-matt/SKILL.md) 描述主流程与三个 on-ramp（triage、diagnosing-bugs、wayfinder）；单票 `implement` 同时需要 ticket 与 spec，两者不能只取其一。

## 如何进行一次真正的 grill

[grilling](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/productivity/grilling/SKILL.md) 把设计建模为依赖树。每轮列出当前所有前置条件已满足的决策问题，编号并给推荐，等待用户回答后重新计算下一轮；不能提前猜尚未决定的前置项。事实由 agent 查证，必要时派新上下文子代理，不让用户代查；但不再要求趁探索子代理运行时先问其余 frontier（#1553）。完成判据是 frontier 为空、每个分支都访问、**every fact looked up**、无静默假设；之后仍需用户确认共同理解才执行（#1574）。用户已有明确决定可以作为上下文，不等于协调者可以假扮用户决定。

[domain-modeling](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/domain-modeling/SKILL.md) 要求即时挑战术语、用场景试探边界、与代码核对；一个仓库通常只有一个 DDD 意义上的 bounded context（#1551）。术语达成一致时按需写 `GLOSSARY.md`，而非预先创建空文件；定义里提到其他术语时加粗引用，并在句子里说明关系（#1485）；同一 context 内泛型名词会产生歧义时，用所属概念限定（如 **Message Action** 而非 **Action**，#1642）。ADR 必须同时满足难以撤回、缺少上下文会令人意外、有真实取舍这三点，才建议创建；已移除 `Status` frontmatter，决策改变时写新 ADR、在 **Considered Options** 记录放弃旧方案的原因并删除旧 ADR（git 保留历史，#1507）。需尊重目标仓库配置的实际路径。

[wayfinder](https://github.com/mattpocock/skills/blob/688f28b1fffc493a91d0d92f4a41ec1a8a853194/skills/engineering/wayfinder/SKILL.md) 用于大到一个会话无法容纳且路径不明的工作，默认解决决策而非实施。其 research 是 AFK，prototype 与 grilling 是 HITL；明确指出 agent 替人回答 grilling 会破坏 HITL。`research` 票总是阻塞一张讨论其发现的 `grilling` 票（#1620）；`prototype` 票直接委托 `prototype` skill（#1549）；resolution 的结论指针写在 `## Decisions so far` 标题下（#1585）；frontier 为空但 `Not yet specified` 非空时地图仍未完成，须先问用户把 fog 转为票（#1621）。故 worker 消息可以由 coordinator 做事实查证和转述，但产品决策与共同理解确认应真实到达人类；能由用户已有明确指令解决的问题无需重复确认。

## 技巧与边界

1. 先检查当前请求、现有 issue/spec、代码、术语及 ADR；区分“用户已经决定”与“还需要决定”，不能把模型的推荐伪装成用户的选择。
2. grill 问彼此独立的当前决策，推荐要说明理由；依赖前一答案的问题放下轮。查证事实与可独立推进的工作不必因问题阻塞。
3. 小任务可按用户和运行环境约束采用轻量澄清，但这属于本项目的适配选择，不能声称上游 README 建议小改动跳过 grill。已有有效 spec/票是续跑入口，不证明当前新需求已经被 grill。
4. spec 发布前检查测试 seam；票图发布前与用户核对切片、阻塞和粒度；用户已明确批准相同决定可复用，发生实质变化时重新确认。
5. 每次交接携带实际原始 skill 路径及对话、issue、研究和提交等上下文指针；跨上下文不能只发“调用 grill”，否则会丢失设计决定和用户声音。
6. `implement` 有票引用时连同其 spec（如有）一起抓；先提交当前分支，再让 `code-review` 审阅本 session 全部 commit，修复叠在新 commit 上。`code-review` 覆盖 merge-base diff 加未跟踪文件（含未提交工作），子代理报告不限 400 字。
7. 边界 mock 的行为须有独立真相源（录制响应、依赖文档/类型、契约测试）；真实依赖不会出现的行为属于 `tdd` 的 **Mock drift** 反模式（#1580）。
8. `handoff` 开头写日期时间并提醒状态可能过期；接手者先核实分支/PR/issue 再行动（#1554）。

## 从 4ae2317 到 688f28b 的核实增量

复核范围是 69 个上游提交（`git log --oneline 4ae2317..688f28b`）；以下只记录影响本项目参考契约的条目：

- `grilling`（#1553, #1574）：删去“探索 subagent 跑着时先问其余 frontier”；完成判据增加 **every fact looked up**。
- `domain-modeling`（#1485, #1507, #1551, #1642）：ADR 移除 `Status` frontmatter；新 ADR 在 **Considered Options** 记录放弃旧方案的原因并删除旧 ADR（git 保留历史）；术语定义内加粗引用其他术语；同域歧义时限定泛型名词；单上下文表述链接 bounded context。
- `tdd`（#1580）：新增 **Mock drift** 反模式：边界 mock 的返回、抛错或写入须有独立真相源（录制响应、依赖文档/类型、契约测试）。
- `to-tickets`（#1495, #1505）：`## Parent (optional)` 写父 issue 标题加引用；无父 issue 时省略该节。
- `handoff`（#1554）：开头写日期时间，提醒状态可能过期，须先核实分支/PR/issue。
- `ask-matt`（#1480）：主流程 + **三个** on-ramp；单票 `implement` 同时需要 ticket + spec。
- `improve-codebase-architecture`（#1539, #1604）：选定候选后同时调用 `grilling` 与 `domain-modeling`；`codebase-design` 以 skill 名称引用，不写成斜杠命令。
- `implement`（#1478, #1548, #1608）：抓票时连同其 spec；先 commit 再调 `code-review`；审阅本 session 全部 commit，修复叠在上面。
- `code-review`（#1532, #1605）：diff 为 `git diff --merge-base <fixed-point>` 加未跟踪文件，覆盖未提交工作；移除子代理报告 400 字上限。
- `implement-spec`（#1537, #1546, #1556）：全部动手工作（含调试）委派新上下文 subagent；draft PR 标记 ready 前重写 PR body（保留 closing references）并把 `code-review` 报告评论到 PR。
- `wayfinder`（#1549, #1585, #1620, #1621）：prototype 票直接委托 `prototype`；结论指针写在 `## Decisions so far` 标题下；research 票总是阻塞讨论其发现的 grilling 票；frontier 为空但 `Not yet specified` 非空时，须先问用户把 fog 转成票，地图才算完成。
- `setup-matt-pocock-skills` GitHub tracker（#1508）：Frontier query 改为读取 map 的 sub-issues API，并保留任务清单回退。
- 目录：`in-progress/` 的 `chief-of-staff` 改名为 `ea`（#1612），新增 `perfect-docs`（#1510, #1511）；`misc/` 移除 `setup-pre-commit`（#1602）。

## 基线与 orchestra-auto 的差异及需验证问题

下表对照调查开始时的基线提交 `51d3cb2`；工作区随后修正了部分规则，当前状态以对应文件为准。

| 当前本项目规则 | 对照上游的判断 |
| --- | --- |
| [通道 B](../../skills/orchestra-auto-zh/SKILL.md) 对边界清楚的小改动直接实施；完整实施通常才 grill | 比上游 README 的建议更宽松。若执行者只凭“小”推断清楚、未核验已知决定及未决问题，就可能静默略过对齐。这是风险推断，不能据此断定某次运行实际漏做。 |
| [应答协议](../../skills/orchestra-auto-zh/references/dispatch-and-comms.md) 决策问人、实现细节代答 | 与避免让用户代查事实的方向一致；但任何未由用户授权的实际设计决策不能由 coordinator 自答。worker 的推荐不是用户确认。须特别保护最终共同理解确认及 `to-spec` 的 seam、`to-tickets` 的票图确认。 |
| [G-docs](../../skills/orchestra-auto-zh/references/preflight-and-spec.md) 要求模板设计文档和 `CONTEXT.md` | 上游 `grill-with-docs` 只组合两个 skill，不保证固定设计文档；当前上游领域术语为 `GLOSSARY.md`，且按需创建。固定文件、模板是项目附加合同，应明确其来源和无产物时的通过方式，避免与上游实际行为冲突。 |
| [阶段映射](../../skills/orchestra-auto-zh/references/dispatch-and-comms.md) 把 `implement` 用于边界清楚的小改动 | 上游描述输入为 spec 或票；若本项目允许用户原话构成工作说明，应明确其证据及与上游的适配，不应暗示上游明确允许无上下文直接实施。 |
| 线性链 grill → spec → tickets → build | 是本项目选择的常见执行路线；上游 `to-tickets` 允许直接消费已充分讨论的对话或计划，也有 wayfinder 等分支。resume 台账的顺序不应成为证明实际发生过用户对齐的替代证据。 |

以上是文档与原文对照，不是对实际历史运行的审计，也不证明任何特定 worker 做过或没做过 grill。
