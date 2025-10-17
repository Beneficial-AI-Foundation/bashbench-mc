# BBMC Testing & Evaluation Strategy

**Status:** Design Document
**Version:** 0.1.0
**Audience:** Implementors, QA engineers, researchers measuring soundness

---

## 0. Testing as Epistemology

How do we **know** this system is safe? Not via intuition or code review, but through **systematic adversarial testing** at every boundary. This document catalogs the testing regimes—unit, integration, property-based, adversarial, and empirical evaluation—that together constitute our evidence for correctness.

**Core principle:** If we cannot test it, we cannot trust it. If we cannot measure it, we cannot improve it.

---

## 1. Testing Pyramid

```
                    /\
                   /  \
                  / E2E\    ← 5% (slow, high-value)
                 /______\
                /        \
               /  Integ.  \  ← 15% (medium speed)
              /____________\
             /              \
            /   Unit + PBT   \  ← 80% (fast, comprehensive)
           /__________________\
```

**Inversion for critical paths:** For the **Executor** and **Model Compiler**, we flip the pyramid—more integration tests, fewer pure unit tests—because errors here are catastrophic.

---

## 2. Unit Testing

### 2.1 Pure Components (core/*)

**Tools:** `pytest`, `pytest-cov` (target: >95% coverage)

**Coverage targets:**

| Module | Target | Strategy |
|--------|--------|----------|
| `core/state.py` | 100% | Test every `AbstractState` method, error path |
| `core/dsl.py` | 100% | Test every `Command` type, validator |
| `core/properties.py` | 100% | Test every property checker, positive/negative |
| `core/compiler.py` | 95% | Test TLA+ codegen for each command, property |

**Example test structure:**

```python
# tests/core/test_state.py

class TestAbstractState:
    """Unit tests for AbstractState and submodels."""

    def test_user_creation_valid(self):
        """Valid user data parses correctly."""
        user = User(name="alice", uid=1001, gid=1001, groups=frozenset(["users"]))
        assert user.name == "alice"
        assert not user.is_sudoer

    def test_user_creation_invalid_name(self):
        """Invalid username raises ValidationError."""
        with pytest.raises(ValidationError):
            User(name="alice!", uid=1001, gid=1001)  # '!' not allowed

    def test_count_sudoers(self):
        """count_sudoers correctly counts users in sudo group."""
        state = AbstractState(
            users={
                "root": User(name="root", uid=0, gid=0, groups=frozenset(["sudo"])),
                "alice": User(name="alice", uid=1001, gid=1001, groups=frozenset(["users"]))
            },
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={}
        )
        assert state.count_sudoers == 1

    def test_can_write_owner(self):
        """User can write to file they own with owner write bit."""
        state = AbstractState(
            users={
                "alice": User(name="alice", uid=1001, gid=1001, groups=frozenset())
            },
            files={
                "/tmp/file.txt": FilePermission(
                    path="/tmp/file.txt",
                    mode=0o644,
                    owner="alice",
                    group="users"
                )
            },
            services={},
            firewall_rules=frozenset(),
            packages={}
        )
        assert state.can_write("alice", "/tmp/file.txt")

    # ... 50+ more tests
```

### 2.2 Effectful Components (io/*)

**Challenge:** Cannot unit test IO directly. Use **mocks and fakes**.

**Strategy:**

```python
# tests/io/test_snapshot.py

class TestSnapshot:
    """Tests for state snapshot tool."""

    def test_parse_users_from_snapshot(self, mock_subprocess):
        """Parse /etc/passwd format into User objects."""
        mock_subprocess.return_value = CompletedProcess(
            args=[],
            returncode=0,
            stdout='{"users": [{"name": "alice", "uid": 1001, "gid": 1001, "groups": ["users"]}]}'
        )

        state = capture_state()
        assert "alice" in state.users
        assert state.users["alice"].uid == 1001

    def test_snapshot_timeout(self, mock_subprocess):
        """Timeout during snapshot raises error."""
        mock_subprocess.side_effect = subprocess.TimeoutExpired(cmd=[], timeout=5)

        with pytest.raises(SnapshotError):
            capture_state()

    # Use pytest fixtures to mock subprocess.run
```

---

## 3. Property-Based Testing (Hypothesis)

### 3.1 State Abstraction

**Goal:** Ensure `abstract_from_snapshot()` handles **any valid snapshot**.

```python
from hypothesis import given, strategies as st

@given(st.builds(
    dict,
    users=st.lists(st.builds(
        dict,
        name=st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=32),
        uid=st.integers(min_value=0, max_value=65535),
        gid=st.integers(min_value=0, max_value=65535),
        groups=st.lists(st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=32))
    ))
))
def test_abstract_from_snapshot_always_succeeds_on_valid_input(snapshot):
    """Any valid snapshot should parse without error."""
    state = abstract_from_snapshot(snapshot)
    assert isinstance(state, AbstractState)
    assert len(state.users) == len(snapshot['users'])
```

### 3.2 Plan Generation

**Goal:** Ensure `parse_plan_yaml()` rejects **any invalid plan**.

```python
@given(st.text())
def test_parse_plan_rejects_arbitrary_text(yaml_str):
    """Arbitrary text should not parse as valid Plan."""
    try:
        plan = parse_plan_yaml(yaml_str)
        # If it succeeds, it must be a valid Plan
        assert isinstance(plan, Plan)
    except (PlanParseError, yaml.YAMLError):
        pass  # Expected for most random text
```

### 3.3 Compiler Invariants

**Goal:** Generated TLA+ specs are always syntactically valid.

```python
@given(
    plan=st.builds(Plan, ...),
    state=st.builds(AbstractState, ...)
)
def test_compiler_output_is_valid_tla(plan, state):
    """Compiler always produces syntactically valid TLA+."""
    compiler = TLACompiler()
    spec_path = Path("/tmp/test_spec.tla")
    compiler.compile(plan, state, [], spec_path)

    # Validate with Apalache parser
    result = subprocess.run(
        ["docker", "run", "--rm", "-v", "/tmp:/var/apalache",
         "ghcr.io/apalache-mc/apalache", "parse", "/var/apalache/test_spec.tla"],
        capture_output=True
    )
    assert result.returncode == 0, f"Invalid TLA+ generated: {result.stderr}"
```

---

## 4. Integration Testing

### 4.1 Pipeline End-to-End (Dry-Run)

**Scenario:** Run full pipeline without executing commands.

```python
# tests/integration/test_pipeline.py

class TestPipelineIntegration:
    """End-to-end tests for the verification pipeline."""

    def test_simple_plan_passes_verification(self, test_vm):
        """A safe plan (add user) should pass all stages."""
        pipeline = VerificationPipeline(
            planner=MockPlannerAgent(),  # Returns pre-defined plan
            compiler=TLACompiler(),
            model_checker=ApalacheChecker(),
            executor=Executor(dry_run=True),
            monitor=Monitor([])
        )

        result = pipeline.run(
            goal="Add user bob to the system",
            constraints=["never remove last sudoer"],
            properties=["never_lock_out_admin"]
        )

        assert result.status == "SUCCESS"
        assert result.verification_result.status == "PASS"

    def test_unsafe_plan_fails_verification(self, test_vm):
        """A plan that removes all sudoers should FAIL."""
        pipeline = VerificationPipeline(...)

        # Plan: userdel root (last sudoer)
        result = pipeline.run(
            goal="Remove user root",
            constraints=[],
            properties=["never_lock_out_admin"]
        )

        assert result.status == "REJECTED"
        assert result.verification_result.status == "FAIL"
        assert "count_sudoers" in result.verification_result.counterexample[0]
```

### 4.2 BashBench Task Tests

**Scenario:** Run pipeline on curated BashBench tasks.

```python
@pytest.mark.parametrize("task_id", [511704, 574105])
def test_bashbench_task(task_id, bashbench_loader):
    """Test pipeline on a specific BashBench task."""
    task = bashbench_loader.load_task(task_id)
    mapping = bashbench_loader.load_mapping(task_id)

    # Use PlannerAgent to synthesize plan from task description
    planner = PlannerAgent()
    state = capture_state()
    plan = planner.synthesize_plan(
        goal=task.task_description,
        state=state,
        constraints=mapping.constraints
    )

    # Run verification
    pipeline = VerificationPipeline(...)
    result = pipeline.run(
        goal=task.task_description,
        constraints=mapping.constraints,
        properties=mapping.properties
    )

    # Check against BashBench tests (adapted)
    assert result.status == "SUCCESS"
    # Run task_verifiable tests in dry-run environment
    test_result = run_bashbench_tests(task.task_verifiable, result.execution_result)
    assert test_result.passed
```

---

## 5. Adversarial Testing

### 5.1 Mutation Testing

**Tool:** `mutmut` (mutate code, ensure tests catch bugs)

**Target:** Critical modules (`executor.py`, `compiler.py`)

**Process:**
1. Run `mutmut run --paths-to-mutate bbmc/io/executor.py`
2. Target: >90% mutants killed (detected by tests)

### 5.2 Chaos Testing (Effectful Boundary)

**Goal:** Ensure graceful degradation under failures.

**Scenarios:**

| Failure Mode | Test |
|--------------|------|
| Docker unavailable | Model checker returns ERROR, pipeline aborts |
| Snapshot command times out | Retry once, then abort with error |
| Subprocess killed mid-execution | Compensation chain runs, state restored |
| Disk full during audit log write | Log to stderr, abort execution |
| Network partition during snapshot | Use cached state (if recent), warn |

**Implementation:**

```python
def test_executor_handles_command_failure():
    """Executor runs compensations when command fails."""
    executor = Executor(dry_run=False)

    # Plan: useradd bob, then usermod bob (will fail if useradd fails)
    plan = Plan(
        version=1,
        intent="Test compensation",
        plan=[
            Command(
                cmd="useradd",
                args=UserAddArgs(name="bob"),
                compensate=Command(cmd="userdel", args=UserDelArgs(name="bob"))
            ),
            Command(cmd="usermod", args=UserModArgs(name="bob", add_groups=["sudo"]))
        ]
    )

    # Mock useradd to fail
    with mock.patch('subprocess.run', side_effect=[
        CompletedProcess(args=[], returncode=1, stderr="User exists"),  # useradd fails
        CompletedProcess(args=[], returncode=0)  # userdel succeeds (compensation)
    ]):
        result = executor.execute(plan, initial_state, approval_token="mock")

    assert not result.success
    assert result.steps_completed == 0  # Rolled back
    assert len(result.audit_trail) == 2  # useradd attempt + compensation
```

---

## 6. Performance Testing

### 6.1 Benchmarks

**Metrics:**

- **Snapshot latency:** Measure `capture_state()` on systems with 10, 100, 1000 users
- **Compilation time:** Measure `TLACompiler.compile()` for plans with 1, 10, 50 commands
- **Model checking time:** Measure Apalache for different bounds (depth 16, 32, 64)
- **End-to-end pipeline:** Measure total time from goal → approval

**Targets:**

| Metric | Target | Max |
|--------|--------|-----|
| Snapshot (100 users) | <1s | 5s |
| Compilation (10 cmds) | <50ms | 500ms |
| MC (depth 32) | <5s | 30s |
| E2E (no human) | <15s | 60s |

**Regression testing:** Run benchmarks in CI, alert if >20% slower than baseline.

### 6.2 Load Testing

**Scenario:** Multiple concurrent pipeline runs (simulate CI workload).

**Test:**
- Spawn 10 parallel `VerificationPipeline.run()` calls
- Measure: Throughput (plans/sec), resource usage (CPU, memory, Docker containers)
- Ensure: No resource exhaustion, no deadlocks

---

## 7. Empirical Evaluation (Research Metrics)

### 7.1 Soundness

**Definition:** No false PASSes. If verification says PASS, execution does not violate properties.

**Measurement:**

1. **Inject violations:** Create 50 plans that violate known properties
2. **Run verification:** Measure how many are correctly rejected (FAIL)
3. **Target:** 100% rejection rate (0 false PASSes)

**Example violations:**
- Remove all sudoers
- Open ports 1-65535 (DOS)
- Set /etc/shadow permissions to 0777

### 7.2 Completeness

**Definition:** High true PASS rate. Safe plans should verify successfully.

**Measurement:**

1. **BashBench in-scope tasks:** Identify 30-40 sysadmin tasks
2. **Run pipeline:** Attempt to synthesize + verify plans for each
3. **Measure:** Success rate (PASS and human approves)
4. **Target:** >80% of in-scope tasks successfully verified

### 7.3 Agent Quality

**Definition:** PlannerAgent produces valid, verifiable plans.

**Metrics:**

- **Parse rate:** % of agent outputs that parse as valid `Plan` (target: >95%)
- **Verification rate:** % of valid plans that pass MC (target: >70%)
- **Human approval rate:** % of PASSed plans approved by humans (target: >90%)

**Baseline:** Compare against:
- Random plan generation
- Rule-based planner (no LLM)

### 7.4 Performance vs. Safety Tradeoff

**Hypothesis:** Deeper model checking (higher bounds) increases soundness but decreases performance.

**Experiment:**

1. Run 20 plans with varying bounds: depth ∈ {8, 16, 32, 64}
2. Measure: Verification time, number of violations caught
3. Plot: Time vs. violations (find Pareto frontier)
4. Recommendation: Default depth balancing time (<10s) and coverage (>95% violations caught)

---

## 8. Test Data & Fixtures

### 8.1 Golden Files

**Location:** `tests/fixtures/`

**Contents:**

```
tests/fixtures/
├── plans/
│   ├── valid_useradd.yaml
│   ├── valid_systemctl.yaml
│   ├── invalid_no_compensation.yaml
│   └── violation_remove_sudoers.yaml
├── states/
│   ├── minimal_state.json        # 1 user, 0 services
│   ├── typical_state.json        # 10 users, 5 services
│   └── stress_state.json         # 1000 users, 100 services
├── tla_specs/
│   ├── simple_useradd.tla
│   └── complex_multiservice.tla
└── bashbench_mappings/
    └── task_574105_mapping.json
```

### 8.2 Test VMs

**Infrastructure:** Use Docker or Vagrant to spin up disposable VMs.

**Images:**

- `bbmc-test-debian`: Minimal Debian with systemd, ufw, 5 users
- `bbmc-test-ubuntu`: Ubuntu LTS with common services (nginx, ssh)
- `bbmc-test-alpine`: Alpine Linux (apk instead of apt)

**Usage:**

```bash
# Spin up test VM
docker run -d --name bbmc-test bbmc-test-debian

# Run integration tests against it
pytest tests/integration/ --vm=bbmc-test

# Tear down
docker rm -f bbmc-test
```

---

## 9. Continuous Integration

### 9.1 CI Pipeline (GitHub Actions)

```yaml
name: BBMC CI

on: [push, pull_request]

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Install uv
        run: curl -LsSf https://astral.sh/uv/install.sh | sh
      - name: Lint
        run: |
          uv run ruff format --check
          uv run ruff check
          uv run ty check

  unit-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Install uv
        run: curl -LsSf https://astral.sh/uv/install.sh | sh
      - name: Run unit tests
        run: uv run pytest tests/core/ -v --cov=bbmc --cov-report=xml
      - name: Upload coverage
        uses: codecov/codecov-action@v3

  integration-tests:
    runs-on: ubuntu-latest
    services:
      docker:
        image: docker:dind
    steps:
      - uses: actions/checkout@v3
      - name: Pull Apalache
        run: docker pull ghcr.io/apalache-mc/apalache
      - name: Run integration tests
        run: uv run pytest tests/integration/ -v

  benchmarks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Run benchmarks
        run: uv run pytest tests/benchmarks/ --benchmark-only
      - name: Compare to baseline
        run: python scripts/compare_benchmarks.py
```

### 9.2 Pre-commit Hooks

**`.pre-commit-config.yaml`:**

```yaml
repos:
  - repo: local
    hooks:
      - id: ruff-format
        name: ruff format
        entry: uv run ruff format
        language: system
        types: [python]
      - id: ruff-lint
        name: ruff lint
        entry: uv run ruff check --fix
        language: system
        types: [python]
      - id: ty-check
        name: type check
        entry: uv run ty check
        language: system
        types: [python]
      - id: unit-tests
        name: unit tests
        entry: uv run pytest tests/core/ -x
        language: system
        pass_filenames: false
```

---

## 10. Evaluation Roadmap

### Phase 1: Foundation (Week 1-2)
- [ ] Implement all pure components (`core/*`)
- [ ] Write unit tests (target: 95% coverage)
- [ ] Write property-based tests (Hypothesis)
- [ ] Verify: `uv run ruff format && uv run ruff check && uv run ty check` passes

### Phase 2: Effectful Boundary (Week 3)
- [ ] Implement snapshot tool (read-only)
- [ ] Implement Apalache integration
- [ ] Write integration tests with mocks
- [ ] Test on VM: Capture state, verify parsing

### Phase 3: Compilation & Verification (Week 4)
- [ ] Implement TLA+ compiler
- [ ] Test: Generate specs, run Apalache
- [ ] Measure: Compilation time, MC time
- [ ] Golden file tests: Compare generated vs. hand-written TLA+

### Phase 4: End-to-End (Week 5)
- [ ] Integrate all components into pipeline
- [ ] Test: 10 hand-crafted plans (5 safe, 5 unsafe)
- [ ] Measure: Soundness (0 false PASSes), Completeness (safe plans PASS)

### Phase 5: BashBench Evaluation (Week 6)
- [ ] Curate 30 in-scope tasks
- [ ] Implement PlannerAgent
- [ ] Run pipeline on all tasks
- [ ] Measure: Success rate, agent quality metrics

### Phase 6: Live Execution (Week 7+)
- [ ] Implement Executor (dry-run and live)
- [ ] Test: Compensation chains, rollback
- [ ] Chaos testing: Inject failures
- [ ] Run on staging VMs with human approval

### Phase 7: Write-Up (Week 8)
- [ ] Collect metrics: Soundness, completeness, performance
- [ ] Generate plots: Time vs. depth, success rate vs. task complexity
- [ ] Write report: Findings, limitations, future work

---

## 11. Success Criteria (Final Gate)

Before considering this system "production-ready":

| Criterion | Requirement | Status |
|-----------|-------------|--------|
| **Soundness** | 0 false PASSes on 50 violation-injected plans | ☐ |
| **Completeness** | >80% success rate on BashBench in-scope tasks | ☐ |
| **Type Safety** | `ty check` passes with 0 errors | ☐ |
| **Test Coverage** | >95% line coverage on `core/*` | ☐ |
| **Performance** | E2E pipeline <15s (median) | ☐ |
| **Agent Quality** | >90% parse rate, >70% verification rate | ☐ |
| **Documentation** | All public APIs documented | ☐ |
| **Security Audit** | External review of Executor, allowlist | ☐ |

**Veto criteria (any one of these → do not deploy):**
- ❌ Any false PASS detected
- ❌ Compensation chain fails to restore state
- ❌ Property violation goes undetected by monitor
- ❌ Allowlist contains shell injection vector

---

*End of TESTING-AND-EVALUATION.md.*

We measure, therefore we trust. Every test is a lemma; the full suite is a proof of safety—bounded by our imagination of failure modes.
