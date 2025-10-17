# BBMC Design Summary

**Status:** Executive Overview
**Version:** 0.1.0
**Audience:** New contributors, reviewers, decision-makers

---

## What Is This?

**BBMC** (BashBench Model Checker) is a prototype system for **formally verified Linux sysadmin automation**. It splits system administration into:

1. **Pure planning** (deterministic, type-checked, verified)
2. **Bounded effectful execution** (model-checked, human-approved, monitored)

The goal: **No unsafe system mutations.** Every change is verified before execution.

---

## Core Insight

Traditional automation (Ansible, Terraform, shell scripts) executes **optimistically**: run commands, hope they work, check afterwards. Failures cascade; rollbacks are best-effort.

**BBMC inverts this**: **Verify first, execute only if proven safe.**

```
Traditional:  Plan → Execute → (Maybe) Check → (Maybe) Rollback
BBMC:         Plan → Verify → Human Approve → Execute → Monitor
```

---

## Architecture at a Glance

```
┌─────────────────────────────────────────────────────────────┐
│                      AGENT LAYER (Untrusted)                │
│  PlannerAgent (Pydantic AI) → Plan (YAML)                   │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ↓
┌─────────────────────────────────────────────────────────────┐
│                   PURE CORE (Type-Safe, Testable)           │
│  • State Abstraction: ConcreteOS → AbstractState            │
│  • Command DSL: YAML → Pydantic Models                      │
│  • Properties: LTL/CTL checkers                             │
│  • Compiler: (Plan, State, Props) → TLA+                    │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ↓
┌─────────────────────────────────────────────────────────────┐
│              VERIFICATION ENGINE (Apalache via Docker)      │
│  TLA+ Spec → Model Checking → PASS/FAIL + Counterexample   │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ↓ (only if PASS)
┌─────────────────────────────────────────────────────────────┐
│                      HUMAN GATE                             │
│  Review Plan + Verification Result → Approve/Reject         │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ↓ (only if approved)
┌─────────────────────────────────────────────────────────────┐
│            EXECUTOR (Effectful, Sealed, Logged)             │
│  Run commands, check properties, compensate on failure      │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ↓
┌─────────────────────────────────────────────────────────────┐
│                   RUNTIME MONITOR                           │
│  Final property check, alert on violations                  │
└─────────────────────────────────────────────────────────────┘
```

---

## Key Components

### 1. **AbstractState** (`core/state.py`)
- **Purpose:** Small, typed representation of OS state
- **Contents:** Users, services, firewall rules, file permissions, packages
- **Pydantic models:** Immutable, validated, with derived queries (`count_sudoers()`, `open_ports()`)

### 2. **Plan DSL** (`core/dsl.py`)
- **Purpose:** Type-safe command sequences
- **Format:** YAML → Pydantic models
- **Allowlist:** Only `useradd`, `usermod`, `systemctl`, `chmod`, `ufw`, etc.
- **Compensations:** Every destructive command has a rollback

### 3. **Properties** (`core/properties.py`)
- **Purpose:** LTL/CTL safety properties
- **Examples:**
  - `G (count_sudoers >= 1)` — Never lock out admin
  - `G (∀port. open(port) → approved(port))` — Only approved ports
  - `F (running(nginx))` — Service eventually runs
- **Implementation:** Python functions over state sequences, translated to TLA+

### 4. **Model Compiler** (`core/compiler.py`)
- **Purpose:** Generate TLA+ specs from plans
- **Input:** Plan + AbstractState + Properties
- **Output:** `.tla` file for Apalache
- **Bounds:** Max depth 64, max 100 users, max 50 services

### 5. **Apalache Integration** (`io/modelchecker.py`)
- **Purpose:** Run model checking via Docker
- **Workflow:** `docker run ... apalache check spec.tla`
- **Output:** PASS/FAIL/TIMEOUT + counterexample trace

### 6. **Executor** (`io/executor.py`)
- **Purpose:** Run approved plans on real system
- **Modes:** Dry-run (simulate) or Live (execute)
- **Safety:** Allowlist, arg sanitization, compensation chains, audit logs

### 7. **PlannerAgent** (`agents/planner.py`)
- **Purpose:** Synthesize plans from natural language goals
- **Tech:** Pydantic AI with structured outputs
- **Tools:** Query state, lookup properties, reference BashBench tasks

---

## Safety Mechanisms

| Mechanism | Layer | Effect |
|-----------|-------|--------|
| **Type system** | Pure | Catch schema errors at parse time |
| **Allowlist** | DSL | Only whitelisted commands accepted |
| **Model checking** | Verification | Catch property violations before execution |
| **Human gate** | Process | Approval required for live changes |
| **Compensations** | Executor | Rollback on failure |
| **Runtime monitor** | Post-execution | Detect violations missed by MC |
| **Audit log** | All stages | Immutable record of every action |

**Defense in depth:** Multiple independent layers. Bypassing one doesn't compromise safety.

---

## BashBench Integration

**BashBench** is a corpus of 257 Bash/shell scripting tasks. We use it to:

1. **Ground experiments:** Test on realistic sysadmin scenarios
2. **Derive properties:** Map task success criteria → LTL formulas
3. **Evaluate agents:** Measure plan synthesis success rate

**Workflow:**

1. Select in-scope tasks (user management, services, firewall, permissions)
2. Create `bashbench_map.json`: Task ID → {atoms, properties, commands}
3. Use `PlannerAgent` to synthesize plans for tasks
4. Adapt BashBench pytest tests → runtime monitors

**Target:** >80% success rate on 30-40 in-scope tasks.

---

## Data Flow (One Plan's Journey)

```
1. Human: "Ensure nginx runs on port 443"
          ↓
2. PlannerAgent: Generates Plan (YAML)
          ↓
3. Validator: Parses YAML → Plan (Pydantic)
          ↓
4. Snapshot: Captures current AbstractState
          ↓
5. Compiler: (Plan, State, Props) → TLA+ spec
          ↓
6. Apalache: Checks spec → PASS
          ↓
7. Human: Reviews, approves (JWT token)
          ↓
8. Executor: Runs commands, logs audit trail
          ↓
9. Monitor: Checks final state, properties hold
          ↓
10. Success: System updated safely
```

**Time budget:** <15s (median), <60s (95th percentile)

---

## Technology Stack

| Layer | Tech |
|-------|------|
| **Language** | Python 3.13+ |
| **Type checking** | Pyright (via `ty`) |
| **Validation** | Pydantic 2.x |
| **Agents** | Pydantic AI |
| **Model checker** | Apalache (TLA+) |
| **Testing** | pytest, Hypothesis |
| **Linting** | Ruff |
| **Benchmark** | BashBench (Bhatt et al.) |

---

## Project Structure

```
bbmc/
├── src/bbmc/
│   ├── core/              # Pure components (state, dsl, properties, compiler)
│   ├── io/                # Effectful (snapshot, executor, monitor, modelchecker)
│   ├── agents/            # Pydantic AI agents (planner, refiner)
│   └── bashbench/         # BashBench integration (loader, mapper, test_adapter)
├── tests/
│   ├── core/              # Unit tests (pure)
│   ├── integration/       # Integration tests (with Docker, VMs)
│   ├── benchmarks/        # Performance tests
│   └── fixtures/          # Golden files (plans, states, TLA+ specs)
├── docs/
│   ├── ARCHITECTURE.md            # System design
│   ├── COMPONENT-SPECS.md         # Detailed module specs
│   ├── VERIFICATION-PIPELINE.md   # Pipeline stages
│   ├── TESTING-AND-EVALUATION.md  # Testing strategy
│   └── DESIGN-SUMMARY.md          # This file
└── data/
    └── bashbench.json     # BashBench corpus
```

---

## Development Workflow

### 1. Add a New Command (e.g., `chown`)

1. Define `ChownArgs(CommandArgs)` in `core/dsl.py`
2. Add `"chown"` to `ALLOWLIST`
3. Implement TLA+ action in `core/compiler.py`
4. Write unit tests (positive, negative, edge cases)
5. Run: `uv run ruff format && uv run ruff check --fix && uv run ty check`
6. Submit PR

### 2. Add a New Property

1. Define formula (LTL/CTL) in `core/properties.py`
2. Implement `checker: Callable[[Sequence[AbstractState]], None]`
3. Implement `to_tla() → str` method
4. Write tests (traces that satisfy/violate)
5. Add to `PROPERTIES` registry

### 3. Test a Plan End-to-End

```bash
# Dry-run mode (safe, no execution)
bbmc plan "Add user alice to sudo group" \
  --properties never_lock_out_admin \
  --dry-run

# Output:
# ✓ Stage 1: Validation PASS
# ✓ Stage 2: State snapshot captured
# ✓ Stage 3: Compiled to TLA+
# ✓ Stage 4: Model checking PASS
# [Human approval prompt]
# ✓ Stage 6: Dry-run completed (no changes)
```

---

## Evaluation Metrics

### Soundness (Safety)
- **No false PASSes:** If MC says PASS, execution never violates properties
- **Target:** 100% on 50 violation-injected plans

### Completeness (Liveness)
- **Safe plans verify:** True positive rate
- **Target:** >80% on BashBench in-scope tasks

### Performance
- **Verification time:** <10s median
- **E2E pipeline:** <15s median (no human delay)

### Agent Quality
- **Parse rate:** >95% (agent outputs valid YAML)
- **Verification rate:** >70% (valid plans pass MC)
- **Human approval rate:** >90% (PASSed plans approved)

---

## Limitations (Known Scope)

1. **Single-node only:** No distributed plans (yet)
2. **Bounded model checking:** Depth limit (64 steps)
3. **No application logic:** Only sysadmin state (users, services, firewall, files, packages)
4. **No databases:** Postgres, MySQL explicitly out of scope
5. **Synchronous:** Assumes quiescent system (no concurrent changes)
6. **Trust in Apalache:** We assume the model checker is sound

---

## Research Questions

1. **Can LLMs synthesize verifiable plans?** (Measure: success rate on BashBench)
2. **Is bounded MC sufficient for sysadmin tasks?** (Measure: depth needed to catch violations)
3. **Do compensations reliably restore state?** (Measure: rollback success rate)
4. **Can properties be derived from task descriptions?** (Measure: automated mapping accuracy)

---

## Next Steps

### Immediate (Weeks 1-2)
1. Implement `core/*` modules (state, dsl, properties, compiler)
2. Write comprehensive unit tests + property-based tests
3. Verify type checking passes

### Short-term (Weeks 3-4)
1. Implement Apalache integration
2. Test TLA+ compilation + model checking
3. Run on 5 hand-crafted plans

### Medium-term (Weeks 5-7)
1. Build PlannerAgent (Pydantic AI)
2. Integrate BashBench tasks
3. Evaluate on 30 tasks
4. Implement live Executor (with human gate)

### Long-term (Months 2-3)
1. Chaos testing (inject failures, measure robustness)
2. Optimize performance (caching, incremental verification)
3. Extend command set (20+ commands)
4. Write research paper

---

## How to Contribute

1. **Read the docs:** Start with this file, then ARCHITECTURE.md
2. **Pick a component:** See open issues or component specs
3. **Follow discipline:**
   - Pydantic for all data structures
   - Type hints mandatory
   - Run `uv run ruff format && uv run ruff check --fix && uv run ty check` before commit
4. **Write tests:** Unit tests + integration tests
5. **Submit PR:** Include rationale, test coverage report

---

## Philosophy

This system embodies a **paranoid worldview**:

- **Agents cannot be trusted:** They hallucinate, make mistakes, or are adversarial
- **Effects are irreversible:** A deleted user, a misconfigured firewall—these have consequences
- **Verification is cheap:** Compared to fixing a broken production system
- **Types are theorems:** Every type annotation is a proof obligation
- **Monitoring is mandatory:** Verification can miss edge cases; monitors catch them

**Motto:** *"Verify, then trust. Monitor forever."*

---

## References

- **BashBench:** Bhatt et al., "BashBench: A Benchmark for Bash Scripting"
- **Apalache:** https://apalache-mc.org
- **TLA+:** Lamport, "Specifying Systems"
- **Pydantic:** https://docs.pydantic.dev
- **Pydantic AI:** https://ai.pydantic.dev

---

## Contact

- **Maintainer:** Quinn Dougherty (quinn.dougherty.forall@gmail.com)
- **Issues:** https://github.com/your-org/bbmc/issues
- **Docs:** https://bbmc.readthedocs.io (future)

---

*End of DESIGN-SUMMARY.md.*

This is not a tool; it is a **discipline**. Every plan is a conjecture. Every verification is a proof. Every execution is an experiment. We proceed with caution, measurement, and—above all—**paranoia**.
