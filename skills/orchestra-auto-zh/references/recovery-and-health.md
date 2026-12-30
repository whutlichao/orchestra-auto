# 失败派活恢复、运行健康度与格式化噪声处置

**什么时候读**：当 `worker-start` 返回 `state: failed`、通过 `health.py` 评估异常或静默 worker 状态，或收尾时发现工作区存在万行级纯重排 diff 时。

## 1. `worker-start` 失败恢复（固定顺序）

绝不对失败的 `worker-start` 做无条件重派或凭记忆 `worker-release`。严格遵循 `closeout.py` 强制顺序：**读回取证并分类 → 结算回读（`worker-show`） → 持久化失败收尾（`failure-record`） → 授权决策（`failure-plan`） → `worker-release`**。

| 分类（`classification`） | 判定依据 | 动作 |
| :--- | :--- | :--- |
| **瞬态基础设施**（`transient_infrastructure`） | 就绪/连接阶段超时、占槽、忙碌，独立重读已恢复且无半成品工作 | 仅在完成步骤 2 与失败收尾后重派 |
| **setup 故障**（`setup_fault`） | setup 命令实际报错或配置错误导致退出 | 修复 setup 根因后再跑；禁往坏环境重派 |
| **隔离/落点故障**（`isolation_fault`） | worktree/分支/落点创建失败 | 记录并走降级方案（串行/逐票回退），不原地重复坏落点 |
| **产物已存在**（`artifact_present`） | worktree 内已产出现实改动或持久交付物 | 先按 `G-impl` 取证验收或打回，严禁覆盖丢失 |
| **权限/配置故障**（`authority_fault`） | 禁用或未配置 agent、缺凭证/权限、设置不可读 | 立即升级（绝不替人换 agent 或借用句柄） |

**分类前取证要求：**
- 运行 `terminal show`、`git worktree list`、`terminal read`、`git -C <worktree> status --porcelain`。记住：终端在 + worktree 在 + setup 零输出退出，它本身**不**证明就是瞬态故障（同样可能是 hook 根本没跑或静默死亡，必须核实 `recovery` 指引与实跑结果）。
- 重跑 setup 前必须满足三项：**幂等**（重跑不损坏状态）、**授权**（安装/迁移/外联在本轮边界内）、**副作用已知**（记下变动以便归因）。**谁执行**：新派发下的 `--setup run`（或涉及凭证审批时由人类执行，协调者不在 worker 目录代跑 setup）。
- **任何未提交工作先对账**，再拿 `worker-show` 回读推进固定命令顺序：

```bash
CLOSEOUT="$SKILLS_ROOT/orchestra-auto-zh/scripts/closeout.py"
<ORCA> orchestration worker-show --dispatch <failed_dispatch_id> --json > /tmp/worker-show.json
<ORCA> orchestration worker-list --json > /tmp/worker-list.json

python3 "$CLOSEOUT" failure-record \
  --run-id <run_id> --dispatch-id <failed_dispatch_id> \
  --task-id <task_id> --attempt <attempt> --worktree <worktree> \
  --classification <classification> \
  --evidence-ref <receipt_or_terminal_ref> \
  --answer-location <answer_location> \
  --read-back /tmp/worker-show.json --compact

python3 "$CLOSEOUT" failure-plan --run-id <run_id> \
  --dispatch-id <failed_dispatch_id> --read-back /tmp/worker-show.json --compact
```

`failure-record` 写入 `"recorded": true`、`"durable": true`、`"outcome": "failure"`、`"classification"`、`"evidence_refs"`、`"mapping"`（失败写进 `closeout-pending/` 并继续拒放），并返回 `"next_action": "authorize-release"`。唯有 `failure-plan` 返回 `"next_action": "release"` 且 `"allowed": true`（若为 `read-settled` / `record-closeout` / `escalate` 则绝不可越步放行），才允许执行：

```bash
<ORCA> orchestration worker-release --dispatch <failed_dispatch_id> --json
```

同类 setup 连续 2 次失败、命中 `authority_fault` 或单票 2 连败触发熔断时，停下报告人类。

- **失败重试契约（`1.4.265` → `1.4.304`）**：完成结算收尾且根因已消除后，必须在原 Task 上使用 `worker-start --task <task_id> --retry-of <dispatch_id> --worktree new-top-level --agent <agent>` 重试（`--retry-of` 必传 `--task`，不可用 `--spec`）。自 Orca `1.4.304` 起，若省略 `--worktree` 与 `--terminal`，`--retry-of` 会默认在同一台机器上复用原失败 Dispatch 的工作区（工作区不存在或未记录则报错），并默认沿用 `--agent` 及成对的 `--model`/`--effort`（本地重试远端归属 Dispatch 仅保留 `--agent`）；需在全新隔离 worktree 中重试时仍应显式传 `--worktree new-top-level --agent <agent>`。Orca 会在单条 `--retry-of` 链连败 3 次后熔断；本 skill 更严格的单票 2 连败熔断会先停下问人，熔断后须经人类明确要求方可通过 `task-update --status ready --run <owning_run_id>` 重开原 Task。
- **重跑范围（`1.4.315` / `1.4.316`）**：仅当回执报告 `failedStage` 时禁止重跑 `worker-start`；没有 `failedStage`（例如 `runtime_unavailable`）时，只执行 CLI 打印的指示，包括它要求的重跑。`circuit_broken` 的配对服务器 Dispatch 会拒绝重试（`1.4.313`）。
- **编排恢复修正要点（`1.4.317` → `1.4.320`）**：pending decision gate 期间 `worker-start` 拒绝认领（`1.4.318`，PR #76152），且新 agent 最终 start refusal 仅探测一次（`1.4.318`，PR #76223）；`worker-start --on` 超时恢复提示现已打印 `--environment local`（`1.4.317`，PR #74633）；held reply 会发出警告并启用 stranded-mail bounce（`1.4.317`，PR #74761），ask 未答通知推迟到协调者读到该 ask 的回合（`1.4.317`，PR #74977）；worker 在被停止的回合后静默会触发告警（`1.4.320`，PR #61075）；已配对服务器 reply 在 Run 不存在时会被丢弃（`1.4.320`，PR #76355），已配对 worker 上已消费报告会确认（`1.4.320`，PR #77032）。
- **恢复与清理更新（`1.4.321` → `1.4.327`）**：
  - **用户关闭（`1.4.322`，PR #79753）**：worker chat 由用户关闭后产生的 escalation 会带 `closedBy: user`。除非用户再次要求，绝不自动重启该 worker。
  - **取消与放弃（`1.4.323`，PR #81507）**：先停止或放弃 worker，再用 `orca orchestration task-update --id <task_id> --status failed --result cancelled --run <owning_run_id>` 记录取消；绝不对 `result: cancelled` 的 Task 自动重试。`worker-abandon` 只对分配加围栏并结算，不执行任何进程或文件系统动作；之后 `worker-stop` 已无法停止该 agent，回执的 warning 会说明如何人工检查并停止。
  - **删除草稿的四条件证明门禁（`1.4.323`，PR #81507）**：仅凭“已取消”绝不授权删除草稿 worktree。执行 `orca worktree rm` 前必须再次同时证明：1）用户明确要求丢弃这份草稿，且 Task、Dispatch、host、worktree 与 branch 完全吻合；2）该 worktree 专为此 worker 创建，未被复用或共享；3）worker 及所有 helper 都是 `exited`——`processAction: none` 的 `stopped`、`helperStopError`、`helperWarning`，以及任何 `kept_open` / `starting` / `unconfirmed` helper 都不算证明；4）该 host 上没有其他 worker、agent、终端或 worktree 使用同一 checkout 或 branch（`worker-list` 的 `scope.source: bound` 只覆盖本 Run）。删除 branch 必须另行获得用户明确确认，绝不能从删除 worktree 的许可推断。
  - **已结算 chat 与围栏（`1.4.322`，PR #79762；`1.4.324`，PR #83297）**：已结算 chat worker 若其 chat 已关闭，可被自动释放，因此关闭 chat 不会让本可释放的 worker 一直存活。邮件会被阻止投递给已由 `worker-stop` 加围栏的 worker；不得把发送或重试视为重新打开或跨越该围栏。
  - **转录恢复与终端状态（`1.4.327`，PR #84306 / #89580 / #89578）**：`worker-read --source transcript` 可能返回 `transcript_required`；按恢复提示去掉 `--cursor` 后改用 `--source auto` 或 `--source terminal` 重试，若没有终端输出则查 `worker_done` 报告 / Task 结果。decision gate 唤醒不会把已完成 Task 重新打开。Orca 关闭期间退出的终端 worker 会在 Orca 恢复后得到上报，不再静默消失。
  - **版本核对**：上述字段名与行为来自 `1.4.327` 的 help/guide；若当前所选 CLI 回报的形状不同，行动前先核对它当前的 help 或 JSON。
- **静默 chat worker（`1.4.309`）**：Orca 会对静默 chat worker 发送一次 2 小时跟进；把它当作单次提醒而非失败证明，先查 `worker-show` / `worker-read` 再决定是否发别的消息。
- **`stopReason: lost` 与 `unverifiable` 存活度安全恢复（`1.4.277`）**：`exited` 确认进程已退出，而 `lost` 并非穷尽退出证明（可能是关闭窗格、重启后无法确认退出或继续、启动失败或 app-server 断连），原 agent 仍可能在运行。当升级消息报告 `stopReason: lost` 且 `liveness: unverifiable`（或 `worker-list` 出现 `attention: ["unverifiable"]`）时，**严禁**自动 `send`、自动 `worker-start --retry-of` 或自主 stop/abandon/release；须先查 `worker-show --dispatch <dispatch_id> --json` 并向用户报告不确定性。排查终端资源账目可用 `worker-list --terminal-state <active|reclaimable|retained|release_pending|release_unknown|released>` 过滤。
- **自动释放、常驻生命周期与级联清理（`orchestration.worker-auto-release.v1` / `1.4.304` / `1.4.320`）**：未保持打开的 worker（**同样适用于 chat worker** 与终端 worker）会在 `worker_done` 后约 2 分钟触发自动释放（见 `worker-show`/`worker-list` 的 `autoReleaseAt`）；worker 重新工作时（如 `send` 或 `--terminal` 复用）会清除 `autoReleaseAt`，再次空闲/结算时重设。`new-top-level` worker（`keepOpenByDefault`）及 `--keep-open` / `worker-keep-open` 会保持打开直至收尾后显式 `worker-release`（可清除 CLI `worker-keep-open`）。用户在 App UI 中选择的 Keep open 仅在 Orca 确认 worker 进程已退出且其 worktree 已删除时才会被 `worker-release` 清除，否则保持 kept（`1.4.320`，PR #77620）。在 `1.4.304` 中，`worker-stop` 会级联停止该 worker 启动的所有 helper（含下级 helper，列于 `helpers`；用户主动保持打开的 helper 继续运行），且 `worker-stop` 与 `worker-release` 还会一并关闭启动时打开的启动页、已完成的 setup 终端（失败或仍在运行的 setup 保持打开）以及该 agent 未带 `--keep-open` 创建的终端（绝不删除 worktree 或关闭复用/既有/用户保持打开的终端）。释放后只要记录仍在，`worker-read --source auto` 仍可读取输出，包括终端已消失的已结算 worker 的已保存输出（`1.4.317`，PR #75701）。

## 2. Run 健康状态机（`health.py`）

一条命令采集实时信号并用原生模式评估（`mode="native"` 默认跳过已退役的 `inbox` / `unacked` / `waiter_slot`，仅长程模式强制 `nested_roster`；`--observation` 保留作历史审计）：

```bash
HEALTH="$SKILLS_ROOT/orchestra-auto-zh/scripts/health.py"
python3 "$HEALTH" collect --run-id "$RUN" --evaluate --compact
python3 "$HEALTH" retry --run-id "$RUN" --compact
```

**五态与最坏优先序（`lost > blocked > unknown > degraded > healthy`）：**
- `healthy`：所有生效信号在窗口内新鲜正常。
- `degraded`：非关键信号老化、`WORKER_WATCH=0`（`watch_disabled` → 改定时查 `worker-list`）或看板陈旧；可继续编排。
- `blocked`：待人类决策 / 单向门 / 审批 / `agentWait` 对象阻塞，不自动越过。
- `lost`：有正面证据表明 worker 已在未发 `worker_done` 下终止（通常由 `unknown` 超时取证后转入）。
- `unknown`：证据缺失或过期 —— 绝不 `healthy`，亦非失败，下一步只做取证。

| 信号 | 来源 | 默认窗口 | 失常后果 |
| :--- | :--- | :--- | :--- |
| `heartbeat` | worker / 台账（`last_heartbeat_at`） | preamble cadence × 2 + 60 秒（preamble 无正周期时不强制） | 有存活证据 `degraded` 否则 `unknown` |
| `inbox phase` | 历史 `state.json`（仅退役循环） | waiting / checking / backoff 15 分；`error` 立即触发 | `degraded` / `blocked` |
| `unacked 批次` | 旧投递文件与 ack 对照 | 每检查点 | `blocked` |
| `worker-list 快照` | Orca `worker-list` | 存在活跃 worker 时 5 分 | `degraded` |
| `worker-show 观测` | Orca `worker-show` | 5 分 | `degraded` |
| `turnStart` | 回执 / 观测 | 120 秒启动窗；10 分钟未证实升级 | `unknown` → 升级 |
| `progress freshness` | `progress.json` | 300 秒 | 仅记 `gap`（不拉高态） |
| `last effective progress` | 台账 / 非心跳有效标记 | 连续 3 轮无有效推进（忽略心跳） | `degraded`（`no_effective_progress`） |
| `reclaimable 终端` | Orca `worker-list` | 结算超 10 分钟未释 | `degraded` |
| `waiter slot 泄漏` | 历史重装进程/锁检查 | 每次重装 | `degraded` / `blocked` |
| `nested roster` | 长程首份报告 | `long_horizon: true` 时必填 | `unknown` → `degraded` |

注意 `observation.agentWait`（即 `worker_show.agent_wait`）：为 `null` 代表 Orca 已确认无等待，为对象代表等待决策即 `blocked`，字段缺失代表从未查过即 `unknown`。写台账失败自动落盘到 `health-pending/` 并在之后 `health.py retry` 补写，不阻断主线。**release 不是健康状态**，健康状态**从不授权 release**。

## 3. 格式化重排噪声恢复

改动出现四位数以上 diff 时，先当调查信号而非直接 `git checkout`。立即把证据备份到仓库外（`git status --porcelain=v1 -uall`、`git diff --binary > worktree.patch`、`git diff --cached --binary > index.patch`、`git ls-files --others --exclude-standard > untracked.txt`；注意已 staged diff 非空不证明工作区全是噪声）。交由 worker 逐文件对账还原噪声；仅当该工作区工具链确实触发了全文件强重排，才写入仅由 `.git/info/exclude` 忽略、不提交的本地配置 `{"format":{"enabled":false}}`。
