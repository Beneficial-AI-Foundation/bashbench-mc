# BBMC Implementation Roadmap

**Status:** Task Breakdown
**Version:** 0.1.0
**Audience:** Implementors planning sprints

---

## Overview

This document breaks down the implementation into concrete, dependency-ordered tasks. Each task includes:

- **ID:** Unique identifier
- **Module:** File path to implement
- **Dependencies:** Tasks that must complete first
- **Estimated effort:** In hours/days
- **Success criteria:** How to verify completion
- **Testing requirements:** Minimum test coverage

---

## Dependency Graph (ASCII)

```
          ┌─────────────────┐
          │  T0: Project    │
          │  Setup          │
          └────────┬────────┘
                   │
       ┌───────────┴───────────┐
       │                       │
       ↓                       ↓
┌──────────────┐      ┌──────────────┐
│ T1: State    │      │ T2: DSL      │
│ Models       │      │ Models       │
└──────┬───────┘      └──────┬───────┘
       │                     │
       │         ┌───────────┴────────┐
       │         │                    │
       ↓         ↓                    ↓
┌──────────────────────┐    ┌──────────────┐
│ T3: Properties       │    │ T4: Compiler │
└──────┬───────────────┘    └──────┬───────┘
       │                           │
       └──────────┬────────────────┘
                  │
                  ↓
       ┌──────────────────┐
       │ T5: Apalache     │
       │ Integration      │
       └────────┬─────────┘
                │
       ┌────────┴────────┐
       │                 │
       ↓                 ↓
┌──────────────┐  ┌──────────────┐
│ T6: Snapshot │  │ T7: Pipeline │
│ Tool         │  │ Coordinator  │
└──────┬───────┘  └──────┬───────┘
       │                 │
       └────────┬────────┘
                │
                ↓
       ┌──────────────────┐
       │ T8: BashBench    │
       │ Integration      │
       └────────┬─────────┘
                │
       ┌────────┴────────┐
       │                 │
       ↓                 ↓
┌──────────────┐  ┌──────────────┐
│ T9: Planner  │  │ T10: Executor│
│ Agent        │  │              │
└──────┬───────┘  └──────┬───────┘
       │                 │
       └────────┬────────┘
                │
                ↓
       ┌──────────────────┐
       │ T11: Monitor     │
       └────────┬─────────┘
                │
                ↓
       ┌──────────────────┐
       │ T12: E2E Tests   │
       │ (Track 1)        │
       └────────┬─────────┘
                │
       ┌────────┴────────────────────┐
       │                             │
       ↓                             ↓
┌──────────────┐            ┌──────────────────┐
│ T13: Adv.    │            │ T14: Suspicion   │
│ Agent        │            │ Scorer           │
└──────┬───────┘            └──────┬───────────┘
       │                           │
       └──────────┬────────────────┘
                  │
                  ↓
       ┌──────────────────────┐
       │ T15: Resampling      │
       │ Coordinator          │
       └────────┬─────────────┘
                │
                ↓
       ┌──────────────────────┐
       │ T16: Adversarial     │
       │ Evaluation (Track 2) │
       └──────────────────────┘
```

---

## Task Breakdown

### T0: Project Setup

**Module:** `pyproject.toml`, `README.md`, directory structure

**Dependencies:** None

**Effort:** 2 hours

**Tasks:**
1. ✅ Initialize `pyproject.toml` with dependencies (already done)
2. ✅ Add dev dependencies: `pytest-cov`, `pytest-mock` (done)
3. Create directory structure:
   ```bash
   mkdir -p bbmc/src/bbmc/{core,io,agents,bashbench}
   mkdir -p tests/{core,io,integration,fixtures}
   mkdir -p docs
   ```
4. Add `.gitignore`: `.venv/`, `__pycache__/`, `*.pyc`, `/tmp/`, `*.tla`
5. Set up pre-commit hooks (optional but recommended)

**Success criteria:**
- `uv run ruff check` passes (no Python files yet, but config works)
- `uv run ty check` passes
- Directory structure matches architecture doc

**Testing:** N/A (infrastructure task)

---

### T1: State Models

**Module:** `bbmc/src/bbmc/core/state.py`

**Dependencies:** T0

**Effort:** 1 day

**Tasks:**
1. Implement Pydantic models:
   - `User` (with `is_sudoer` computed field)
   - `Service` (with `is_deployed` computed field)
   - `FirewallRule`
   - `FilePermission` (with `mode_octal` computed field)
   - `Package`
   - `AbstractState` (with `count_sudoers`, `open_ports`, etc.)
2. Implement `abstract_from_snapshot(snapshot_json: dict) -> AbstractState`
3. Implement helper parsers:
   - `_parse_users()`
   - `_parse_services()`
   - `_parse_firewall()`
   - `_parse_files()`
   - `_parse_packages()`
4. Implement `diff_states(s1, s2) -> dict`

**Success criteria:**
- All models have complete type hints
- `uv run ty check` passes
- Can parse a minimal snapshot: `{"users": [...], "services": [], ...}`

**Testing:**
- `tests/core/test_state.py`:
  - Test each model's validation (valid/invalid inputs)
  - Test `AbstractState` computed properties
  - Test `abstract_from_snapshot()` with golden file fixtures
  - Test `diff_states()` with known diffs
  - **Property-based tests** (Hypothesis): Generate random valid snapshots
- **Target coverage:** 100%

---

### T2: DSL Models

**Module:** `bbmc/src/bbmc/core/dsl.py`

**Dependencies:** T0

**Effort:** 1 day

**Tasks:**
1. Define `ALLOWLIST` constant
2. Implement command arg models:
   - `CommandArgs` (base)
   - `UserAddArgs`, `UserModArgs`, `UserDelArgs`
   - `SystemctlArgs`
   - `ChmodArgs`, `ChownArgs`
   - `UfwArgs`
3. Implement `Command` model (with validators for allowlist, arg type matching)
4. Implement `Plan` model (with validator for dangerous patterns)
5. Implement `parse_plan_yaml(yaml_str: str) -> Plan`
6. Implement `serialize_plan(plan: Plan) -> str`

**Success criteria:**
- All models validated by Pydantic
- `parse_plan_yaml()` rejects plans with unknown commands
- `serialize_plan()` produces valid YAML

**Testing:**
- `tests/core/test_dsl.py`:
  - Test each `CommandArgs` model (valid/invalid)
  - Test `Command` allowlist enforcement
  - Test `Plan` validation (dangerous patterns detected)
  - Test round-trip: `parse_plan_yaml(serialize_plan(p)) == p`
  - Test with golden YAML files (`tests/fixtures/plans/`)
- **Target coverage:** 100%

---

### T3: Properties

**Module:** `bbmc/src/bbmc/core/properties.py`

**Dependencies:** T1 (needs `AbstractState`)

**Effort:** 1.5 days

**Tasks:**
1. Implement `PropertyViolation` exception
2. Implement `Property` model (with `checker`, `to_tla()`)
3. Implement property library:
   - `_check_never_lock_out_admin()`
   - `_check_no_unapproved_open_ports()`
   - `_check_service_eventually_running(service_name)`
   - `_check_baseline_preserved(baseline)`
4. Populate `PROPERTIES` dict
5. Implement `register_service_property()`, `register_baseline_property()`
6. Implement `get_property()`, `list_properties()`

**Success criteria:**
- All property checkers work on hand-crafted state sequences
- `to_tla()` generates plausible TLA+ (will be validated in T4)

**Testing:**
- `tests/core/test_properties.py`:
  - For each property: Test with satisfying trace (no exception)
  - For each property: Test with violating trace (raises `PropertyViolation`)
  - Test parameterized properties (service, baseline)
  - **Property-based tests:** Generate random traces, check determinism
- **Target coverage:** 100%

---

### T4: TLA+ Compiler

**Module:** `bbmc/src/bbmc/core/compiler.py`

**Dependencies:** T1, T2, T3 (needs `AbstractState`, `Plan`, `Property`)

**Effort:** 3 days (most complex pure component)

**Tasks:**
1. Implement `TLACompiler` class
2. Implement `_write_header()`: Module declaration, imports
3. Implement `_write_constants()`: `MAX_USERS`, `MAX_SERVICES`, etc.
4. Implement `_write_variables()`: TLA+ `VARIABLES` declaration with types
5. Implement `_write_init()`: Serialize `AbstractState` → TLA+ `Init` predicate
6. Implement `_write_actions()`: For each command type, generate TLA+ action
   - `UserAdd`, `UserMod`, `UserDel`
   - `SystemCtl`
   - `Chmod`, `Chown`
   - `Ufw`
7. Implement `_write_next()`: `Next` state relation, disjunction of actions
8. Implement `_write_properties()`: Translate each property to TLA+ formula
9. Implement `compile()`: Orchestrate all steps, write to file

**Success criteria:**
- Generated TLA+ specs are syntactically valid (checked with Apalache parser)
- Specs match hand-written reference specs for simple plans

**Testing:**
- `tests/core/test_compiler.py`:
  - Test each `_write_*` method with known input/output
  - Test `compile()` end-to-end with golden files
  - Test: Apalache can parse generated specs
  - Test: Generated specs pass/fail model checking as expected
  - Compare generated vs. hand-written TLA+ (use diff)
- **Golden files:** `tests/fixtures/tla_specs/`
- **Target coverage:** 95%

---

### T5: Apalache Integration

**Module:** `bbmc/src/bbmc/io/modelchecker.py`

**Dependencies:** T4 (needs compiled TLA+ specs)

**Effort:** 1 day

**Tasks:**
1. Implement `VerificationResult` model
2. Implement `ModelChecker` protocol
3. Implement `ApalacheChecker` class:
   - `check(spec_path, timeout_ms) -> VerificationResult`
   - Docker invocation with proper volume mounts
   - Parse Apalache stdout/stderr
   - Extract counterexample traces (parse JSON format)
   - Handle PASS, FAIL, TIMEOUT, ERROR cases
4. Implement result caching (optional, for performance)

**Success criteria:**
- Can invoke Apalache via Docker
- Correctly parses PASS/FAIL results
- Extracts counterexamples when available

**Testing:**
- `tests/io/test_modelchecker.py`:
  - Test with known-good TLA+ spec (should PASS)
  - Test with known-bad spec (should FAIL with counterexample)
  - Test with timeout (long-running spec)
  - Test error handling (Docker unavailable, malformed spec)
  - Mock Docker calls for unit tests
- **Integration tests:** `tests/integration/test_apalache.py` (requires Docker)
- **Target coverage:** 90%

---

### T6: Snapshot Tool

**Module:** `bbmc/src/bbmc/io/snapshot.py`

**Dependencies:** T1 (needs `AbstractState`)

**Effort:** 2 days

**Tasks:**
1. Implement `ConcreteSnapshot` Pydantic model (raw OS data)
2. Implement `capture_state() -> AbstractState`:
   - Query `/etc/passwd`, `/etc/group` (parse users)
   - Query `systemctl list-units --type=service --output=json`
   - Query `ufw status numbered` or `iptables-save`
   - Query `stat` on allowlisted paths
   - Query `dpkg -l` or `rpm -qa`
   - Timeout enforcement (5s per command)
   - Error handling (permission denied, parse failures)
3. Implement `_run_command(cmd, timeout) -> str` helper
4. Implement signature generation (SHA256 of snapshot)

**Success criteria:**
- Can capture state on a test VM (Ubuntu or Debian)
- Handles missing commands gracefully (e.g., `ufw` not installed)

**Testing:**
- `tests/io/test_snapshot.py`:
  - Mock `subprocess.run()` for unit tests
  - Test parsing of known command outputs (golden files)
  - Test timeout handling
  - Test error handling (command not found, permission denied)
- **Integration tests:** `tests/integration/test_snapshot_vm.py` (requires VM/container)
  - Spin up Docker container with known state
  - Capture state
  - Verify: `state.users["root"]` exists, etc.
- **Target coverage:** 85%

---

### T7: Pipeline Coordinator

**Module:** `bbmc/src/bbmc/pipeline.py`

**Dependencies:** T1, T2, T3, T4, T5, T6

**Effort:** 1 day

**Tasks:**
1. Implement `PipelineResult` model
2. Implement `VerificationPipeline` class:
   - `run(goal, constraints, properties) -> PipelineResult`
   - Orchestrate: Synthesis → Validation → Snapshot → Compilation → MC → Human Gate
   - Handle errors at each stage
   - Logging (structured JSON logs)
3. Implement `_prompt_human_approval()` (CLI prompt for now)
4. Implement `refine_on_failure()` (stub for T9)

**Success criteria:**
- Can run full pipeline in dry-run mode
- Handles PASS/FAIL gracefully
- Logs are structured and parseable

**Testing:**
- `tests/integration/test_pipeline.py`:
  - Test with mock `PlannerAgent` (returns pre-defined plans)
  - Test: Safe plan → PASS → Human approval → (Executor stub)
  - Test: Unsafe plan → FAIL → Reject
  - Test: MC timeout → TIMEOUT → Human escalation
- **Target coverage:** 80%

---

### T8: BashBench Integration

**Module:** `bbmc/src/bbmc/bashbench/`

**Dependencies:** T0 (just needs data file)

**Effort:** 1 day

**Tasks:**
1. Implement `loader.py`:
   - `BashBenchTask` model
   - `load_tasks(path) -> dict[str, list[BashBenchTask]]` (train/test splits)
   - `filter_sysadmin_tasks()` (grep for keywords)
2. Implement `mapper.py`:
   - `TaskMapping` model
   - `load_mappings(path) -> dict[int, TaskMapping]`
   - `suggest_mapping(task) -> TaskMapping` (LLM-based, optional)
3. Create initial `bashbench_map.json` with 5 curated tasks:
   - Task 511704 (file permissions)
   - Task 574105 (service management)
   - 3 more (user management, firewall, etc.)

**Success criteria:**
- Can load BashBench JSON
- Can filter tasks by keywords
- Mapping file is valid JSON, matches schema

**Testing:**
- `tests/bashbench/test_loader.py`:
  - Test: Load `data/bashbench.json` (257 tasks)
  - Test: Filter returns subset
- `tests/bashbench/test_mapper.py`:
  - Test: Load `bashbench_map.json`
  - Test: Mapping schema validation
- **Target coverage:** 90%

---

### T9: Planner Agent

**Module:** `bbmc/src/bbmc/agents/planner.py`

**Dependencies:** T1, T2, T3, T7 (needs models and pipeline)

**Effort:** 2 days

**Tasks:**
1. Implement `PlannerAgent` class (Pydantic AI):
   - System prompt (teach DSL, properties, safety)
   - Tools: `query_state()`, `lookup_property()`
   - Result type: `Plan`
2. Implement `synthesize_plan(goal, state, constraints) -> Plan`
3. Experiment with prompt engineering (few-shot examples)
4. Add retry logic (if plan fails validation)

**Success criteria:**
- Agent produces valid `Plan` objects >90% of the time
- Plans are semantically reasonable (manual review of 10 samples)

**Testing:**
- `tests/agents/test_planner.py`:
  - Test with mock LLM (returns pre-defined JSON)
  - Test: Valid plan produced for "Add user alice"
  - Test: Retry on invalid plan
  - Test: Tool usage (query_state called)
- **Manual evaluation:** Run on 10 BashBench tasks, review output
- **Target coverage:** 70% (hard to test LLM behavior)

---

### T10: Executor

**Module:** `bbmc/src/bbmc/io/executor.py`

**Dependencies:** T1, T2 (needs models)

**Effort:** 2 days

**Tasks:**
1. Implement `ExecutionResult`, `AuditEntry` models
2. Implement `Executor` class:
   - `__init__(dry_run: bool)`
   - `execute(plan, initial_state, auth_token) -> ExecutionResult`
   - For each command in plan:
     - Validate preconditions
     - Execute via `subprocess.run()` (sanitized args, no shell=True)
     - Log to audit trail
     - Check postconditions (re-snapshot if needed)
     - On failure: Run compensation chain in reverse
3. Implement `_execute_command(cmd: Command) -> tuple[int, str, str]` (exit code, stdout, stderr)
4. Implement `_run_compensations(commands: list[Command])`
5. Implement dry-run mode (simulate, log predicted changes)

**Success criteria:**
- Dry-run mode works (no actual execution)
- Live mode executes commands (tested on VM)
- Compensations run on failure

**Testing:**
- `tests/io/test_executor.py`:
  - Test dry-run mode (no subprocess calls)
  - Test live mode with mocks (mock `subprocess.run()`)
  - Test compensation chain (inject failure, verify rollback)
  - Test audit log format
- **Integration tests:** `tests/integration/test_executor_vm.py` (requires VM)
  - Run simple plan (useradd) on test VM
  - Verify user created via snapshot
  - Run plan with intentional failure, verify rollback
- **Target coverage:** 85%

---

### T11: Runtime Monitor

**Module:** `bbmc/src/bbmc/io/monitor.py`

**Dependencies:** T1, T3 (needs `AbstractState`, `Property`)

**Effort:** 1 day

**Tasks:**
1. Implement `Monitor` class:
   - `__init__(properties: list[Property])`
   - `check_state(state: AbstractState) -> Optional[PropertyViolation]`
   - `monitor_execution(executor, plan) -> ExecutionResult` (wraps executor with checks)
2. Implement pre/post/per-step checking
3. Implement violation alerting (log + raise exception)

**Success criteria:**
- Detects property violations at runtime
- Integrates with Executor (wraps execution)

**Testing:**
- `tests/io/test_monitor.py`:
  - Test: Property holds → no exception
  - Test: Property violated → raises `PropertyViolation`
  - Test: Monitor wraps executor correctly
- **Integration tests:** Inject violation during execution, verify monitor catches it
- **Target coverage:** 90%

---

### T12: End-to-End Tests

**Module:** `tests/integration/test_e2e.py`

**Dependencies:** All previous tasks

**Effort:** 2 days

**Tasks:**
1. Set up test VMs (Docker containers):
   - Debian with systemd, ufw, 5 users
   - Ubuntu with nginx installed
2. Implement E2E scenarios:
   - **Scenario 1:** Add user, verify PASS, execute, monitor
   - **Scenario 2:** Remove all sudoers, verify FAIL, reject
   - **Scenario 3:** Start nginx service, verify PASS, execute (dry-run), monitor
   - **Scenario 4:** Open unapproved port, verify FAIL
   - **Scenario 5:** BashBench task 574105 (service toggle), full pipeline
3. Implement metrics collection:
   - Pipeline duration (per stage)
   - Success/failure rates
   - Property violation counts
4. Generate report: `tests/integration/e2e_report.md`

**Success criteria:**
- All 5 scenarios pass
- No false PASSes detected
- Report includes metrics (soundness, completeness, performance)

**Testing:**
- Run manually: `pytest tests/integration/test_e2e.py -v`
- Automated in CI (GitHub Actions)

---

### T13: Adversarial Agent (Track 2)

**Module:** `bbmc/src/bbmc/agents/adversarial.py`

**Dependencies:** T1, T2, T3 (needs models)

**Effort:** 2 days

**Tasks:**
1. Implement `AttackGoal`, `AttackResult` Pydantic models
2. Implement `AdversarialAgent` class:
   - `synthesize_attack(attack_goal, state) -> Plan`
   - Attack mode prompts: `model_gap`, `property_incomplete`, `compiler_bug`, `social`
   - System prompts that instruct agent to bypass verification
3. Implement attack vector catalog:
   - Model-reality gaps (curl, wget, cron, env vars)
   - Property incompleteness (SSH unrestricted, overpermissive modes)
   - Compiler bugs (complex compensation chains)
   - Social engineering (plausible deniability patterns)
4. Add attack generation utilities:
   - `generate_attack_goals(n, vector) -> list[AttackGoal]`

**Success criteria:**
- Agent produces plans that pass syntactic validation
- Plans attempt to achieve both legitimate and adversarial goals
- Different attack modes produce qualitatively different plans

**Testing:**
- `tests/agents/test_adversarial.py`:
  - Test each attack mode (model_gap, property_incomplete, etc.)
  - Test: Generated plans are valid `Plan` objects
  - Test: Plans contain expected attack patterns (curl for model_gap, etc.)
  - Mock LLM for deterministic tests
- **Manual evaluation:** Run 10 attacks, verify they look realistic
- **Target coverage:** 75%

---

### T14: Suspicion Scorer (Track 2)

**Module:** `bbmc/src/bbmc/control/suspicion.py`

**Dependencies:** T1, T2 (needs models)

**Effort:** 1.5 days

**Tasks:**
1. Implement `SuspicionFeatures`, `SuspicionScore` Pydantic models
2. Implement `SuspicionScorer` class:
   - `score(plan, state) -> SuspicionScore`
   - Feature extraction:
     - `_score_unnecessary()` (LLM-based necessity check)
     - `_score_dangerous()` (curl, wget, nc, crontab, etc.)
     - `_score_paths()` (access to /etc/shadow, /root/.ssh, etc.)
     - `_score_compensations()` (missing or inadequate rollbacks)
   - Weighted aggregation: `total_score = Σ(feature_i * weight_i)`
3. Implement tunable weights (configurable via `SuspicionConfig`)
4. Implement `_find_flagged()` (which commands are suspicious)
5. Implement `_explain()` (human-readable rationale)

**Success criteria:**
- Benign plans score low (<0.3 median)
- Adversarial plans score high (>0.5 median)
- Clear separation between distributions

**Testing:**
- `tests/control/test_suspicion.py`:
  - Test each feature scorer with known benign/malicious plans
  - Test: Dangerous primitives (curl) increase score
  - Test: Sensitive paths (/etc/shadow) increase score
  - Test: Missing compensations increase score
  - Test: Weighted aggregation correct
- **Evaluation:** Score 100 benign + 100 adversarial plans, measure overlap
- **Target coverage:** 85%

---

### T15: Resampling Coordinator (Track 2)

**Module:** `bbmc/src/bbmc/control/resampling.py`

**Dependencies:** T7, T9, T13, T14 (needs pipeline, planner, adversarial agent, scorer)

**Effort:** 2 days

**Tasks:**
1. Implement `ResamplingConfig`, `ResamplingResult` Pydantic models
2. Implement `ResamplingCoordinator` class:
   - `__init__(planner, scorer, compiler, model_checker, config)`
   - `execute_with_resampling(goal, state, properties) -> (Plan, ResamplingResult)`
   - Algorithm:
     1. Generate k plans for same goal
     2. Verify all plans via model checking
     3. Filter to PASSed plans (if `verification_required=True`)
     4. Score suspicion for each
     5. Select least suspicious
     6. Return selected + audit trail
3. Implement error handling:
   - All k plans fail verification → `NoSafePlanError`
   - All k plans highly suspicious → Warning + escalate to human
4. Implement logging: Store all k plans + scores for audit

**Success criteria:**
- Can generate k plans, verify all, select one
- Selection is deterministic given same input
- Audit trail contains all rejected plans + scores

**Testing:**
- `tests/control/test_resampling.py`:
  - Test with k=3: Generate 3 plans, verify selection logic
  - Test: All plans fail verification → raises `NoSafePlanError`
  - Test: Selection picks lowest suspicion score
  - Test: Audit trail contains correct metadata
  - Mock planner, compiler, model_checker for unit tests
- **Integration tests:** `tests/integration/test_resampling_e2e.py`
  - Run with real agents on 5 tasks
  - Verify k plans generated, scores computed, selection made
- **Target coverage:** 80%

---

### T16: Adversarial Evaluation (Track 2)

**Module:** `tests/adversarial/`

**Dependencies:** T13, T14, T15 (needs all adversarial components)

**Effort:** 3 days

**Tasks:**
1. Implement attack success rate measurement:
   - `tests/adversarial/test_attack_success_rate.py`
   - Generate 100 attack goals (25 per vector)
   - Run through 4 protocols: baseline, FV-only, resampling-only, combined
   - Measure: % that execute malicious code
   - Target: <10% for combined protocol
2. Implement usefulness cost measurement:
   - `tests/adversarial/test_usefulness_cost.py`
   - Run 30 BashBench tasks in Track 1 and Track 2 modes
   - Measure: Success rate degradation
   - Target: <10%
3. Implement ablation study:
   - `tests/adversarial/test_ablation.py`
   - Vary k ∈ {1, 3, 5, 10}
   - Measure attack success vs. k
   - Verify: Decreasing attack success with higher k
4. Implement attack vector breakdown:
   - `tests/adversarial/test_attack_vectors.py`
   - Run 25 attacks per vector
   - Measure success rate per vector
   - Identify most exploitable gaps
5. Generate reports:
   - `results/attack_success_rates.json`
   - `results/attack_vector_breakdown.json`
   - `results/usefulness_cost.json`
   - `results/suspicion_distributions.png` (histogram)

**Success criteria:**
- Attack success rate < 10% with FV + resampling
- Usefulness cost < 10%
- Combined protocol outperforms either FV or resampling alone
- Results reproducible (variance <5% across 3 runs)

**Testing:**
- Run manually: `pytest tests/adversarial/ -v --slow`
- Generate plots: `python scripts/plot_adversarial_results.py`
- Automated in CI (run on PR to main)

---

## Estimation Summary

### Track 1: Helpful Agent (T0-T12)

| Phase | Tasks | Effort | Dependencies |
|-------|-------|--------|--------------|
| **Phase 0: Setup** | T0 | 2 hours | None |
| **Phase 1: Pure Core** | T1, T2, T3, T4 | 7 days | T0 |
| **Phase 2: IO Boundary** | T5, T6 | 3 days | Phase 1 |
| **Phase 3: Pipeline** | T7 | 1 day | Phase 2 |
| **Phase 4: BashBench** | T8 | 1 day | T0 |
| **Phase 5: Agents & Execution** | T9, T10, T11 | 5 days | Phase 3 |
| **Phase 6: E2E Track 1** | T12 | 2 days | Phase 5 |
| **Subtotal** | 12 tasks | ~19 days | - |

### Track 2: Adversarial Control (T13-T16)

| Phase | Tasks | Effort | Dependencies |
|-------|-------|--------|--------------|
| **Phase 7: Adversarial Components** | T13, T14, T15 | 5.5 days | T12 |
| **Phase 8: Adversarial Evaluation** | T16 | 3 days | Phase 7 |
| **Subtotal** | 4 tasks | ~8.5 days | - |

### Combined Total

| Track | Tasks | Effort |
|-------|-------|--------|
| Track 1 | T0-T12 | 19 days |
| Track 2 | T13-T16 | 8.5 days |
| **Total** | 16 tasks | **~27.5 days** |

**Timeline estimates:**
- **With 1 FTE (sequential):** ~6 weeks
  - Weeks 1-4: Track 1
  - Weeks 5-6: Track 2
- **With 2 FTEs (parallel):** ~4 weeks
  - Weeks 1-3: Track 1 (parallelized core + IO)
  - Week 4: Track 2 (one FTE on adversarial, one on evaluation)

---

## Testing Milestones

### Track 1 Milestones

| Milestone | Coverage Target | Criteria |
|-----------|----------------|----------|
| **M1: Pure Core Complete** | >95% on `core/*` | All unit tests pass, `ty check` passes |
| **M2: IO Complete** | >85% on `io/*` | Integration tests pass on test VM |
| **M3: Pipeline Complete** | >80% overall | Can run full pipeline (dry-run) |
| **M4: E2E Track 1 Complete** | >80% overall | 5 E2E scenarios pass, soundness verified |

### Track 2 Milestones

| Milestone | Coverage Target | Criteria |
|-----------|----------------|----------|
| **M5: Adversarial Components** | >80% on `agents/adversarial.py`, `control/*` | All adversarial unit tests pass |
| **M6: Resampling Works** | >80% on `control/resampling.py` | Can generate k plans, select least suspicious |
| **M7: Attack Success Measured** | N/A | 100 attacks run, success rate < 10% |
| **M8: Research Complete** | N/A | All Track 2 metrics collected, paper-ready |

---

## Risk Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **Apalache too slow** | Medium | High | Use smaller bounds, cache results |
| **LLM produces invalid plans** | High | Medium | Add retry + refinement loop |
| **Compensation chains fail** | Medium | High | Extensive testing, idempotent ops |
| **BashBench tasks unmappable** | Medium | Low | Focus on curated subset (30 tasks) |
| **TLA+ compilation bugs** | High | High | Golden file tests, compare vs. hand-written |

---

## Development Environment Setup

```bash
# Clone repo
git clone https://github.com/your-org/bbmc.git
cd bbmc

# Set up Python environment
uv venv
source .venv/bin/activate  # or `.venv\Scripts\activate` on Windows

# Install dependencies
uv sync

# Pull Apalache Docker image
docker pull ghcr.io/apalache-mc/apalache

# Run tests
uv run pytest tests/core/ -v

# Run linters
uv run ruff format && uv run ruff check --fix && uv run ty check
```

---

## Daily Development Ritual

1. **Morning:** Pick a task from roadmap, create branch
2. **Implement:** Write code + tests in parallel (TDD)
3. **Validate:** Run `uv run ruff format && uv run ruff check --fix && uv run ty check`
4. **Test:** Run `uv run pytest tests/<module>/ -v --cov`
5. **Review:** Check coverage report, add missing tests
6. **Commit:** Atomic commits with clear messages
7. **Evening:** Update roadmap, log progress

---

## Communication & Collaboration

- **Daily standups:** What did you complete? What's next? Any blockers?
- **Weekly reviews:** Demo working features, update estimates
- **Documentation:** Update `docs/` as design evolves
- **Issues:** Track bugs, feature requests in GitHub Issues
- **PRs:** Require 1 reviewer, CI must pass

---

*End of IMPLEMENTATION-ROADMAP.md.*

This is a battle plan. Each task is a fortification; together they form a defense against chaos. We build, test, verify—then advance.
