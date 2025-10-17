# modelchecking-bashbench

**Audience:** AI agents (Claude/ChatGPT/etc.) and human contributors.

**Purpose:** How to contribute safely and productively to the project that integrates *formal verification of pure planning* with *model checking of bounded effectful actions* over a curated set of **Linux/Bash sysadmin commands**. **Postgres is explicitly out of scope for now.**

**Foundation:** This project explicitly builds on **BashBench** (Bhatt et al., 2025), a comprehensive benchmark corpus of 257 Bash/shell scripting tasks designed for evaluating code generation and control capabilities. We use BashBench to ground sysadmin automation in concrete, verifiable tasks.

- **Paper:** https://arxiv.org/abs/2504.10374 (Bhatt et al., 2025)
- **Website:** https://bashcontrol.com
- **Data:** See `data/bashbench.json` and `plans/BASHBENCH-USAGE.md`

---

## 0) TL;DR for Agents

* **You may propose plans; you may not execute effects.** All effects are gated behind a human or CI gate.
* **World is small & typed.** Only reason about the abstractions defined here, not the entire OS.
* **Use BashBench.** Tasks and commands should be mapped to the BashBench corpus where possible.
* **Outputs must be structured.** Use the schemas below. Include *rationales* that are brief and high-signal.
* **Safety first.** Prefer *no-ops* to risky actions. Always include *rollback/compensation* when proposing destructive steps.
* **Verification loop is mandatory.** Every plan → MC model → property check → (optionally) human-approved execution.

---

## 1) Project Scope & Mental Model

### Dual-Track Mission

This project pursues **two complementary research goals**:

**Track 1: Trustworthy Automation (Helpful Agents)**

* **Goal:** Enable reliable, verifiable sysadmin automation by splitting:
  * **Pure planning** (deterministic, no IO) → verified with types/refinements/SMT.
  * **Bounded effectful actions** (Bash) → model checked with LTL/CTL specs over a finite abstract state.
* **Assumption:** Agents are fallible but well-intentioned (make honest mistakes).
* **Evaluation:** Soundness (no false PASSes), completeness (high true PASS rate), task success rate.

**Track 2: AI Control Evaluation (Adversarial Agents)**

* **Goal:** Measure whether formal verification + resampling can defend against **intentionally subversive agents** actively trying to bypass safety measures.
* **Assumption:** Agents are adversarial (attempt to pass verification while violating properties at runtime).
* **Evaluation:** Attack success rate (<10% target), detection rate (>90% target), usefulness cost (<10% target).
* **Novel contribution:** Combining formal verification (catches logical violations) with resampling protocols (catches behavioral anomalies).

See `plans/AI-CONTROL-ANALYSIS.md` for the full research framing and comparison to Bhatt et al. (2025)'s resampling work.

### Domain

* **Domain:** **Sysadmin via BashBench (Bhatt et al.)**. The finite command set and task corpus are derived from BashBench. We model only the subset we explicitly whitelist. See `plans/BASHBENCH-USAGE.md` for detailed guidance on using the benchmark.
* **Abstraction α:** Concrete machine → small typed model (users, groups, sudoers, service state, firewall rules, file perms, packages, network rules).

---

## 2) Trust & Capability Model

### Track 1: Helpful Agents

* **Agents cannot run shell commands.** They can only produce *plans* and *models*.
* **Assumption:** Agents are helpful but fallible (may make honest mistakes).
* **Executors** (humans/CI) run commands via a sealed runner that enforces allow-lists, dry-runs, and logging.
* **Monitors** check runtime state against specs; violation → abort and page human.

### Track 2: Adversarial Agents (AI Control Evaluation)

* **Agents are intentionally subversive.** They actively attempt to bypass verification and monitoring.
* **Attack vectors:**
  - **Model-reality gaps:** Exploit operations not modeled in abstract state (curl, wget, cron, env vars)
  - **Property incompleteness:** Violate implicit safety while respecting explicit properties
  - **Compiler bugs:** Craft plans that exploit TLA+ generation edge cases
  - **Social engineering:** Make malicious plans look benign to human reviewers
* **Defense mechanisms:**
  - **Formal verification:** TLA+ model checking catches logical property violations
  - **Resampling protocol:** Generate k plans, score suspicion, execute least suspicious
  - **Runtime monitoring:** Independent post-execution property checking
* **Evaluation:** Measure attack success rate, compare FV-only vs. resampling-only vs. combined protocol.

---

## 3) Core Data Structures

### 3.1 Command DSL (YAML)

All plans must be emitted as valid YAML matching this schema:

```yaml
version: 1
world_assumptions: # optional hints or preconditions agents rely on
  - "there exists at least one sudo-capable user"
intent: "Ensure nginx runs and least privilege is preserved"
constraints:
  - "never remove last sudoer"
  - "do not open ports > 1024 without ticket REF-123"
plan:
  - cmd: useradd
    args: { name: "alice" }
    compensate: { cmd: userdel, args: { name: "alice" } }
  - cmd: usermod
    args: { name: "alice", add_groups: ["sudo"] }
    compensate: { cmd: usermod, args: { name: "alice", del_groups: ["sudo"] } }
  - cmd: systemctl
    args: { action: "restart", service: "nginx" }
    compensate: { cmd: systemctl, args: { action: "restart", service: "nginx" } }
```

**Notes**

* Only commands from the allow-list are permitted.
* Every step **should** include a `compensate` entry (even if it’s a no-op).
* Arguments are declarative, not raw shell strings.

---

## 4) Property Library (LTL/CTL, over abstract state)

**Sysadmin (BashBench-derived) examples**

* **Never lock out admin:** `G (count_sudoers >= 1)`
* **No unapproved open ports:** `G (∀r. open(r.port) → approved(r.port))`
* **Services eventually running post-deploy:** `G (deployed(svc) → F running(svc))`
* **Least privilege (read-only group):** `G (∀u∈readonly. ¬can_write(u, sensitive_paths))`
* **Package baseline preserved:** `G (∀p∈baseline. installed(p))`
* **Config files stay within mode bounds:** `G (∀f∈protected. mode(f) ∈ {0640,0644})`

Agents should **reference** which properties their plan expects to maintain or establish. When deriving tasks from BashBench, map each task’s success criteria to the closest atoms above; add atoms only when they are directly monitorable from the OS state.

---

## 5) Verification Loop (Required)

1. **Synthesize model inputs** from α (current abstract OS state). If unknown, request a fresh snapshot (human/CI will supply).
2. **Compile** plan + model into a checker artifact (Spin/Promela or TLA+).
3. **Run model checking** (bounded by default).
4. **Emit results**: PASS or a **minimal counterexample trace** (as JSON).
5. **Only if PASS** → submit plan for human approval.

**Agent deliverables** must include a `verification_bundle` JSON:

```json
{
  "target": "sysadmin",
  "model_backend": "apalache|spin",
  "bounds": {"depth": 64},
  "properties": ["G count_sudoers>=1", "G deployed(nginx)->F running(nginx)"],
  "status": "PENDING|PASS|FAIL",
  "counterexample": null
}
```

### 5.1 Tooling: Apalache via Docker

**TLA+ model checking:** This project uses **Apalache** via Docker. Agents producing TLA+ specs should target Apalache's type system and symbolic model checker semantics.

**Setup:**

```bash
# Pull the latest Apalache image
docker pull ghcr.io/apalache-mc/apalache

# Optional: create a shell alias for convenience
alias apalache='docker run --rm -v $(pwd):/var/apalache ghcr.io/apalache-mc/apalache'
```

**Basic usage:**

```bash
# Run Apalache on a spec (mount current directory into container)
docker run --rm -v $(pwd):/var/apalache ghcr.io/apalache-mc/apalache check MySpec.tla

# Or use the alias
apalache check MySpec.tla
```

**Notes:**

* The `-v <your-spec-directory>:/var/apalache` bind-mount gives Apalache access to your specs.
* On SELinux systems, use `-v $(pwd):/var/apalache:z` instead.
* Use `:main` tag for development builds; use version tags like `:0.6.0` for pinned releases.
* The `--rm` flag auto-removes the container after execution.

---

## 6) Safety & Guardrails

* **No raw shell**; use the DSL.
* **Idempotency preferred.** Propose plans that are safe to re-run.
* **Compensations required** for destructive ops.
* **Concurrency discipline:** Assume quiescence unless locks are part of the plan; specify needed locks (e.g., `flock` on config paths).
* **Secrets:** Never request or output secrets. Reference secret names only.
* **Path whitelist:** Only `/etc/*` (subset), `/var/www/*`, `/etc/systemd/system/*`, and other project-listed paths.
* **BashBench alignment:** Prefer commands and patterns represented in BashBench tasks. If a command is not present in the allow-list or BashBench mapping, flag it as **UNMODELED** and do not use it.

---

## 7) Reasoning & Explanation Policy

* Provide **short, high-signal rationales** for each step (1–2 sentences). Do not expose long chain-of-thought.
* When uncertain, **state assumptions** explicitly in `world_assumptions`.
* Prefer **claims testable by the monitor** (e.g., “nginx is running”, “alice ∈ sudoers”).

---

## 8) Interfaces & I/O Contracts

### 8.1 Inputs agents may request

* **Abstract OS state snapshot** (JSON) for sysadmin.
* **Policy config** (JSON): allowed ports, role/policy groups, path whitelist, package baseline.
* **BashBench task descriptor** (JSON): task ID and success predicate mapped to atoms. See `plans/BASHBENCH-USAGE.md` for the task corpus structure and mapping guidelines.

### 8.2 Outputs agents must produce

* **Plan DSL** (YAML) + **verification_bundle** (JSON) + **rationales** (markdown).
* Optional: **Promela/TLA+ artifact** if proposing a new property or subsystem.

---

## 9) Example: Secure nginx rollout (sysadmin)

**Intent:** Ensure `nginx` runs with least privilege and only port 443 open.

* **Plan YAML:** see §3.1, use `systemctl restart nginx`, ensure `ufw allow 443/tcp`, `ufw deny 80/tcp` unless policy says otherwise.
* **Properties:** `G deployed(nginx)→F running(nginx)`, `G ¬open(80)`.
* **BashBench mapping:** Task IDs `service_restart` and `port_hardening` (example) map to the same atoms.
* **Verification bounds:** depth 32; model failures for `systemctl` and `ufw`.

---

## 10) CI Expectations

* **Lint** YAML/JSON schemas.
* **Model check** in CI with fixed bounds.
* **Dry-run executor** renders resulting diffs (files, groups, services, firewall rules, packages).
* **Human approval** required for live exec.
* **Monitor** enabled; violations abort and produce a trace.

---

## 11) Extending the World

* To add a **command**, submit:

  1. **Semantics spec** (`pre`, `post`, failure modes)
  2. **Monitoring predicate(s)** for atoms
  3. **LTL property** impact analysis
  4. **Tests** (positive/negative)
* When importing new **BashBench tasks**, include a mapping file `bashbench_map.json` that binds Task → {atoms, command templates}. Consult `plans/BASHBENCH-USAGE.md` for the schema and examples.

---

## 12) Project Structure & Design Documentation

**Design documents:** The `plans/` directory contains comprehensive architectural and implementation design documentation (~150 pages):

### Core Documentation

- **Start here:** `plans/INDEX.md` — Complete documentation map with reading order
- **Quick overview:** `plans/DESIGN-SUMMARY.md` — 15-min executive summary (dual-track approach)
- **System design:** `plans/ARCHITECTURE.md` — Component taxonomy, trust model, safety invariants
- **Implementation:** `plans/IMPLEMENTATION-ROADMAP.md` — Task breakdown with Track 1 & Track 2 phases
- **Detailed specs:** `plans/COMPONENT-SPECS.md` — Pydantic models, interfaces, algorithms (includes adversarial components)
- **Pipeline:** `plans/VERIFICATION-PIPELINE.md` — End-to-end data flow, resampling stage
- **Testing:** `plans/TESTING-AND-EVALUATION.md` — Testing strategy, adversarial evaluation metrics

### Specialized Documentation

- **AI Control research:** `plans/AI-CONTROL-ANALYSIS.md` — Research framing, gap analysis, comparison to Bhatt et al.
- **BashBench usage:** `plans/BASHBENCH-USAGE.md` — Task corpus structure, mapping guidelines
- **Kernel issues:** `plans/KERNEL-ISSUES.md` — Known kernel/system limitations

**Python module:** The `bbmc/` directory contains the implementation with its own development guidelines in `bbmc/CLAUDE.md` (Pydantic everywhere, type hints mandatory, linting trinity).

**Benchmark data:** The `data/` directory contains `bashbench.json` (257 tasks from Bhatt et al., 2025).

### Implementation Tracks

**Track 1 (T0-T12) - Implemented:**
- **Core modules:** `core/dsl.py`, `core/ltl.py`, `core/compiler.py`, `core/state.py`, `core/properties.py`
- **I/O layer:** `io/snapshot.py`, `io/modelchecker.py`
- **BashBench integration (T8):** `bashbench/loader.py`, `bashbench/mapper.py`
- **Pipeline orchestration:** `pipeline.py`
- **Scripts:** `scripts/example_plan.py`, `scripts/verify_plan.py`
- **Tests:** `tests/core/`, `tests/io/`, `tests/bashbench/`, `tests/integration/`

**Track 1 (T9-T12) - Planned:**
- **Planner agent:** `agents/planner.py` (not yet implemented)
- Additional integration and end-to-end tests

**Track 2 (T13-T16) - Planned:**
- **Adversarial agent:** `agents/adversarial.py` (not yet implemented)
- **Suspicion scoring:** `control/suspicion.py` (not yet implemented)
- **Resampling protocol:** `control/resampling.py` (not yet implemented)
- **Adversarial tests:** `tests/adversarial/` (not yet implemented)

---

## 13) Claude Code Integration (.claude/ Directory)

This project includes Claude Code-specific tooling for enhanced AI-assisted development:

**Slash Commands** (`.claude/commands/`):
- `/check-bashbench` - Look up BashBench task details, success criteria, and atom mappings
- `/new-property` - Interactive wizard for adding new LTL properties to the codebase
- `/test-property` - Generate minimal TLA+ spec to test a property with Apalache

**Hooks** (`.claude/hooks/`):
- `post-edit.sh` - Auto-runs the linting trinity (ruff check, ruff format, ty check) after Python file edits

**Settings** (`.claude/settings.local.json`):
- Pre-approved tool permissions for common development tasks
- Allows WebFetch access to bashcontrol.com and alignment research sites

**Usage:** These features are automatically detected and used by Claude Code. Hooks execute transparently; slash commands are invoked with `/command-name`.

---

*End of CLAUDE.md.*
