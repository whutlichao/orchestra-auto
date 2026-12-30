# Failed Dispatch Recovery, Run Health, and Reflow Noise

**When to read**: when `worker-start` returns `state: failed`, when `health.py` reports a non-healthy state or a worker goes silent, or when a worktree shows multi-thousand-line reflow noise at teardown.

## 1. Failed `worker-start` Recovery (Strict Order)

Never unconditionally retry a failed `worker-start` or run `worker-release` from memory. Follow the strict sequence enforced by `closeout.py`: **classify & read evidence → settled read-back (`worker-show`) → durable `kind: closeout` (`failure-record`) → authorization (`failure-plan`) → `worker-release`**.

| Class (`classification`) | Evidence Criteria | Action |
| :--- | :--- | :--- |
| **Transient infrastructure** (`transient_infrastructure`) | Readiness/connection stage failed on timeout/busy/contended slot; re-read succeeds; no half-done work | Safe to re-dispatch **only after** step 2 & settlement closeout |
| **Setup fault** (`setup_fault`) | Setup hook fails or reports real error | Diagnose & fix hook cause; do not re-dispatch into broken setup |
| **Isolation / placement fault** (`isolation_fault`) | Worktree/branch/placement creation failed | Degrade (serial or per-ticket fallback); never retry broken placement |
| **Artifact already present** (`artifact_present`) | Worktree already holds real uncommitted work / deliverable | Preserve & verify under `G-impl`; never discard or re-create blindly |
| **Authority / configuration fault** (`authority_fault`) | Disabled/unconfigured agent, missing credential/permission, unreadable settings | Escalate immediately; never substitute another agent or borrow handles |

**Evidence bar before classifying:**
- Inspect `terminal show`, `git worktree list`, `terminal read`, `git -C <worktree> status --porcelain`. Note: terminals present + worktree present + setup exited with `tail: []` does **not** by itself prove a transient fault (it equally fits a dead/unrun hook — verify recovery guidance & actual hook behavior).
- **Re-running setup** requires all three conditions: **Idempotent** (safe second run), **Authorized** (installs/migrations/network inside round scope), **Side-effect aware** (pre-state recorded so effects can be attributed). **Who executes it**: the worker's own `--setup run` on fresh dispatch or the human if credentials/approval needed (coordinator never runs setup inside worker worktree).
- **Reconcile any uncommitted work** before touching or releasing the worktree. Read back settlement (`worker-show`) then run `closeout.py` strictly in order:

```bash
CLOSEOUT="$SKILLS_ROOT/orchestra-auto/scripts/closeout.py"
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

`failure-record` verifies `"recorded": true`, `"durable": true`, `"outcome": "failure"`, `"classification"`, `"evidence_refs"`, `"mapping"`, returning `"next_action": "authorize-release"` (failed writes spill to `closeout-pending/` and keep release refused). Only when `failure-plan` returns `"next_action": "release"` and `"allowed": true` (`read-settled` / `record-closeout` / `escalate` otherwise — release never turns unsettled into settled) may you run:

```bash
<ORCA> orchestration worker-release --dispatch <failed_dispatch_id> --json
```

Stop and ask the user if setup fails twice, fault is `authority_fault`, or the per-ticket breaker (2 consecutive failures) trips.

- **Retrying a failed attempt (`1.4.265` → `1.4.304`)**: after settlement closeout and root-cause change, retry on the same Task with `worker-start --task <task_id> --retry-of <dispatch_id> --worktree new-top-level --agent <agent>` (`--retry-of` requires `--task`, never `--spec`). In Orca `1.4.304`, omitting `--worktree` and `--terminal` reuses the failed Dispatch's workspace on the same machine (failing if that workspace is gone or unrecorded) and defaults `--agent` plus paired `--model`/`--effort` when neither is passed (retrying a remote-owned Dispatch locally keeps only `--agent`); continue passing explicit `--worktree new-top-level --agent <agent>` when retrying in a fresh isolated worktree. Orca circuit-breaks a Dispatch after 3 failed starts in one `--retry-of` chain; our 2-failure per-ticket breaker stops earlier to ask the user, and reopening after a breaker requires explicit user authorization (`task-update --status ready --run <owning_run_id>`).
- **Rerun scope (`1.4.315` / `1.4.316`)**: only a reported `failedStage` forbids rerunning `worker-start`; without it (such as `runtime_unavailable`), do only what the CLI prints, including a rerun it asks for. A `circuit_broken` paired-server dispatch refuses retry (`1.4.313`).
- **Orchestration recovery updates (`1.4.317` → `1.4.320`)**: `worker-start` refuses claims while a decision gate is pending (`1.4.318`, PR #76152), and a new agent's final start refusal is probed only once (`1.4.318`, PR #76223); `worker-start --on` timeout recovery hints now print `--environment local` (`1.4.317`, PR #74633); held replies emit warnings and arm the stranded-mail bounce (`1.4.317`, PR #74761), and an ask's unanswered notice waits until the coordinator turn that read it (`1.4.317`, PR #74977); a worker going silent after a stopped turn triggers an alert (`1.4.320`, PR #61075); paired-server replies for a missing Run are dropped (`1.4.320`, PR #76355), and consumed reports on paired workers are acknowledged (`1.4.320`, PR #77032).
- **Recovery and teardown updates (`1.4.321` → `1.4.327`)**:
  - **User closure (`1.4.322`, PR #79753)**: an escalation whose worker chat was closed by the user carries `closedBy: user`. Never auto-restart that worker unless the user asks again.
  - **Cancellation and abandonment (`1.4.323`, PR #81507)**: stop or abandon the worker, then record cancellation with `orca orchestration task-update --id <task_id> --status failed --result cancelled --run <owning_run_id>`; never auto-retry a Task whose result is `cancelled`. `worker-abandon` only fences and settles the assignment: it performs no process or filesystem action, afterwards `worker-stop` cannot stop that agent, and the receipt's warning says how to check and stop it by hand.
  - **Discard proof gate (`1.4.323`, PR #81507)**: a cancellation alone never authorizes deleting the draft worktree. Before `orca worktree rm`, prove all four conditions again immediately beforehand: (1) the user explicitly asked to discard this draft and the exact Task, Dispatch, host, worktree, and branch match; (2) the worktree was created for this worker, never reused or shared; (3) the worker and every helper are `exited`—`stopped` with `processAction: none`, `helperStopError`, `helperWarning`, or any `kept_open` / `starting` / `unconfirmed` helper is not proof; and (4) no other worker, agent, terminal, or worktree on that host uses the checkout or branch (`worker-list` with `scope.source: bound` covers only your Run). Delete the branch only with separate explicit user confirmation; never infer it from permission to remove the worktree.
  - **Settled chats and fencing (`1.4.322`, PR #79762; `1.4.324`, PR #83297)**: a settled chat worker whose chat was closed can be auto-released, so a closed chat does not keep an otherwise releasable worker live. Mail is blocked to a worker already fenced by `worker-stop`; do not treat a send or retry as reopening or crossing that fence.
  - **Transcript recovery and terminal state (`1.4.327`, PR #84306 / #89580 / #89578)**: `worker-read --source transcript` can return `transcript_required`; follow its recovery hint and retry that read without `--cursor` using `--source auto` or `--source terminal`, or use the `worker_done` report/Task result when no terminal output exists. A decision-gate wake never reopens a completed Task. Terminal workers that exited while Orca was down are reported when Orca returns, rather than disappearing silently.
  - **Version check**: these field names and behaviors come from the 1.4.327 help/guides; if the selected CLI reports a different shape, verify its current help or JSON before acting.
- **Silent chat worker (`1.4.309`)**: Orca sends one 2-hour follow-up to a silent chat worker; treat it as a single nudge, not proof of failure, and inspect `worker-show` / `worker-read` before sending anything else.
- **Safe recovery on `stopReason: lost` and `unverifiable` liveness (`1.4.277`)**: `exited` confirms process exit, whereas `lost` is non-exhaustive (pane close, unverified restart recovery, failed start, or app-server drop) and the original agent may still be running. When an escalation reports `stopReason: lost` with `liveness: unverifiable` (or `worker-list` shows `attention: ["unverifiable"]`), **never** automatically call `send`, `worker-start --retry-of`, `worker-stop`, `worker-abandon`, or `worker-release`: inspect `worker-show --dispatch <dispatch_id> --json` first and report the uncertainty to the user. Filter terminal accounting cleanly with `worker-list --terminal-state <active|reclaimable|retained|release_pending|release_unknown|released>`.
- **Auto-release, kept-open & cascading teardown (`orchestration.worker-auto-release.v1` / `1.4.304` / `1.4.320`)**: non-kept-open workers—including **chat workers** as well as terminal workers—schedule automatic release ~2 minutes after `worker_done` (`autoReleaseAt` in `worker-show`/`worker-list`); `autoReleaseAt` clears when the worker resumes work (such as `send` or `--terminal` reuse) and resets when it goes idle/settles again. `new-top-level` workers (`keepOpenByDefault`) and `--keep-open` / `worker-keep-open` workers stay open until `worker-release` (which clears CLI `worker-keep-open`). A Keep open chosen by the user in the app UI is cleared by `worker-release` only when Orca confirms the worker's process exited and its worktree was deleted; otherwise the worker stays kept (`1.4.320`, PR #77620). In `1.4.304`, `worker-stop` cascades to stop every helper started by that worker and theirs (listed in `helpers`; user kept-open helpers stay running), and both `worker-stop` and `worker-release` also close startup tabs opened by the start, the setup terminal once setup has finished (failed or still-running setup stays open), and terminals the worker's agent created without `--keep-open` (never deleting the worktree or closing reused/pre-existing/user-kept-open terminals). `worker-read --source auto` stays readable after release while transcript/chat history exists, including saved output for settled workers whose terminal is gone (`1.4.317`, PR #75701).

## 2. Run Health State Machine (`health.py`)

Collect live native-wake signals and evaluate in one step (`mode="native"` omits retired `inbox` / `unacked` / `waiter_slot` unless supplied, and requires `nested_roster` only for long-horizon runs; `--observation` stays supported for historical audits):

```bash
HEALTH="$SKILLS_ROOT/orchestra-auto/scripts/health.py"
python3 "$HEALTH" collect --run-id "$RUN" --evaluate --compact
python3 "$HEALTH" retry --run-id "$RUN" --compact
```

**Five states & worst-of precedence (`lost > blocked > unknown > degraded > healthy`):**
- `healthy`: all active signals inside window.
- `degraded`: non-critical stale signal, `WORKER_WATCH=0` (`watch_disabled` → periodic `worker-list`), or stale projection; orchestration may continue.
- `blocked`: pending decision / one-way door / approval / `agentWait` object.
- `lost`: positive proof worker terminated without `worker_done` (normally transitioned from `unknown` on expiry + termination evidence).
- `unknown`: missing/expired/unverifiable evidence — **never `healthy`** and never failure; next step is `collect_evidence`.

| Signal | Source | Default Window | When Unhealthy |
| :--- | :--- | :--- | :--- |
| `heartbeat` | Worker / ledger (`last_heartbeat_at`) | preamble cadence × 2 + 60 s grace (optional unless positive cadence in preamble) | `degraded` if positive liveness else `unknown` |
| `inbox phase` | Historical `state.json` (retired loop only) | waiting / checking / backoff 15 min; `error` immediate | `degraded` / `blocked` |
| `unacked batch` | Legacy delivery vs ack receipts | every checkpoint | `blocked` |
| `worker-list snapshot` | Orca `worker-list` | 5 min while active workers > 0 | `degraded` |
| `worker-show observation` | Orca `worker-show` | 5 min | `degraded` |
| `turnStart` | Receipt / observation | 120 s window; escalate after 10 min unproven | `unknown` → escalate |
| `progress freshness` | `progress.json` | 300 s | `gap` only (never raises state) |
| `last effective progress` | Ledger / non-heartbeat markers | 3 consecutive non-progress rounds (heartbeats ignored) | `degraded` (`no_effective_progress`) |
| `reclaimable terminal` | Orca `worker-list` | > 10 min past settlement | `degraded` |
| `waiter-slot leak` | Legacy reinstall check | every reinstall | `degraded` / `blocked` |
| `nested roster` | Long-horizon first report | required when `long_horizon: true` | `unknown` → `degraded` |

Note on `observation.agentWait` (`worker_show.agent_wait`): `null` means Orca checked and no wait exists; an object means `blocked` on a decision; absent means `unknown` (Orca never checked). Failed health ledger writes persist to memory and `health-pending/` (`health.py retry`), never blocking orchestration. **Release is not a health state**: `health alone never authorizes it` — settlement + closeout do.

## 3. Formatter Reflow Noise Recovery

An abnormally large `git diff --numstat` (e.g., thousands of lines wrapped at ~80 columns) is an investigation signal, never permission to `git checkout -- .`. Before restoring anything, export evidence outside the repo (`git status --porcelain=v1 -uall`, `git diff --binary > worktree.patch`, `git diff --cached --binary > index.patch`, `git ls-files --others --exclude-standard > untracked.txt`; note non-empty staged index does not mean unstaged hunks are pure noise). Have the worker reconcile file by file from edits/commits, backing up every real change before restoring noisy files. Only if the worker's active tooling truly forces formatting reflow against repo style, add a locally excluded override (`{"format":{"enabled":false}}` in worktree root, excluded via `.git/info/exclude` — never committed).
