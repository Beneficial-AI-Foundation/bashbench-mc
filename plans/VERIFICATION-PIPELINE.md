# BBMC Verification Pipeline

**Status:** Design Document
**Version:** 0.1.0
**Audience:** System integrators, CI engineers, paranoid auditors

---

## 0. The Pipeline as Ritual

Each plan traverses a **gauntlet** of validation stages. Only plans that survive all stages earn the right to mutate system state. This document specifies the gauntlet's architecture—the sequence of gates, checks, and kill-switches that enforce safety.

Think of this as a **criticality ladder**: each rung higher increases confidence that the plan will not corrupt the system.

---

## 1. Pipeline Stages

### Stage 0: Synthesis (Untrusted Agent)

**Input:** Natural language goal + current state
**Output:** Draft plan (YAML)
**Agent:** `PlannerAgent` (Pydantic AI)
**Trust Level:** ⚠️ ZERO

**Substeps:**

1. **Parse goal:** Extract intent, constraints from natural language
2. **Query state:** Use `state.AbstractState` to understand current system
3. **Lookup commands:** Reference `dsl.ALLOWLIST` for available operations
4. **Draft plan:** Generate `Plan` object via Pydantic AI structured output
5. **Self-critique:** Agent checks for obvious violations (no sudoers, too many ports)
6. **Emit YAML:** Serialize `Plan` to YAML string

**Failure modes:**
- Agent hallucinates non-existent commands → Caught by Stage 1 validation
- Agent proposes unsafe plan → Caught by Stage 3 model checking
- Agent times out → Return partial plan with warning flag

**Observability:**
- Log: Agent prompt, response, retry count
- Metric: Success rate (valid YAML produced)

---

### Stage 1: Syntactic Validation (Pure)

**Input:** Plan YAML
**Output:** Validated `Plan` object OR parse error
**Module:** `dsl.parse_plan_yaml()`
**Trust Level:** ✅ HIGH (Pydantic enforces schema)

**Checks:**

1. **YAML parse:** Is it well-formed YAML?
2. **Schema validation:** Does it match `Plan` Pydantic model?
3. **Allowlist check:** Are all `cmd` values in `ALLOWLIST`?
4. **Type coherence:** Do `args` match `cmd` (e.g., `useradd` gets `UserAddArgs`)?
5. **Constraint presence:** Does plan removing sudoers have explicit constraint?

**Rejection criteria:**
- Any Pydantic `ValidationError` → **REJECT immediately**
- Unknown command → **REJECT with suggestion** (typo fix via Levenshtein distance)
- Missing safety constraints → **WARN and prompt human review**

**Observability:**
- Log: Validation errors with JSON path to offending field
- Metric: Parse success rate

**Performance:** <1ms for typical plans

---

### Stage 2: State Snapshot (Effectful, Read-Only)

**Input:** None (queries live system)
**Output:** `AbstractState` object
**Module:** `io.snapshot.capture_state()`
**Trust Level:** ⚠️ MEDIUM (depends on OS, but read-only)

**Substeps:**

1. **User enumeration:** Parse `/etc/passwd` + `/etc/group`
2. **Service query:** `systemctl list-units --type=service --output=json`
3. **Firewall query:** `ufw status numbered` or `iptables-save`
4. **File permissions:** `stat` on allowlisted paths
5. **Package list:** `dpkg -l` (Debian) or `rpm -qa` (RedHat)
6. **Abstraction:** Pass raw data through `state.abstract_from_snapshot()`
7. **Signature:** Compute SHA256 of snapshot JSON for tamper detection

**Failure modes:**
- Command timeout (5s) → Retry once, then abort
- Parse error → Raise `StateAbstractionError`, halt pipeline
- Permission denied → Log warning, mark entity as "unknown" in state

**Observability:**
- Log: Raw command outputs (for debugging), snapshot JSON
- Metric: Snapshot latency, success rate

**Performance:** <2s for typical system

---

### Stage 3: Model Compilation (Pure)

**Input:** `Plan` + `AbstractState` + `[Property]`
**Output:** TLA+ spec file (`.tla`)
**Module:** `compiler.TLACompiler.compile()`
**Trust Level:** ✅ HIGH (deterministic, tested)

**Substeps:**

1. **Load properties:** Filter `PROPERTIES` dict based on plan's declared properties
2. **Encode state:** Serialize `AbstractState` into TLA+ `Init` predicate
3. **Encode actions:** Generate TLA+ action for each `Command` in plan
4. **Encode properties:** Translate LTL/CTL formulas to TLA+ temporal logic
5. **Bounded model hints:** Set depth=64, max_users=100, max_services=50
6. **Write file:** Output to `/tmp/bbmc-{plan_id}.tla`

**Failure modes:**
- Unsupported command → Raise `CompilerError`, halt pipeline
- TLA+ syntax error → Bug in compiler (internal error, page dev)
- State too large → Warn about performance, proceed anyway

**Observability:**
- Log: Generated TLA+ spec (full text)
- Metric: Compilation time, spec size (lines)

**Performance:** <100ms for plans with <20 commands

---

### Stage 4: Model Checking (Effectful, Docker)

**Input:** TLA+ spec file
**Output:** `VerificationResult` (PASS/FAIL + counterexample)
**Module:** `io.modelchecker.ApalacheChecker.check()`
**Trust Level:** 🟡 MEDIUM-HIGH (depends on Apalache soundness)

**Substeps:**

1. **Docker invocation:**
   ```bash
   docker run --rm \
     -v /tmp:/var/apalache \
     ghcr.io/apalache-mc/apalache \
     check --inv=SafetyInvariant /var/apalache/bbmc-{plan_id}.tla
   ```

2. **Timeout enforcement:** Kill after 60s (configurable)

3. **Output parsing:**
   - Exit code 0 + "No violation found" → **PASS**
   - Exit code 1 + counterexample trace → **FAIL**
   - Exit code 2 (timeout) → **TIMEOUT**
   - Other → **ERROR**

4. **Counterexample extraction:**
   - Parse Apalache's JSON trace format
   - Reconstruct `[AbstractState]` sequence
   - Attach to `VerificationResult`

5. **Result caching:** Store result keyed by (plan hash, state hash, properties)

**Failure modes:**
- Docker not available → **ERROR: Environment misconfigured**
- Apalache crashes → **ERROR: MC failure** (assume unsafe, reject plan)
- Timeout → **TIMEOUT: Inconclusive** (human review required)

**Observability:**
- Log: Docker stdout/stderr, Apalache trace (full)
- Metric: Checking time, cache hit rate, PASS/FAIL/TIMEOUT counts

**Performance:** 1-10s for typical plans, 60s worst-case (timeout)

---

### Stage 5: Human Review Gate (Manual)

**Input:** `VerificationResult` + `Plan`
**Output:** Approval token OR rejection
**Interface:** CLI prompt, web UI, or Slack bot
**Trust Level:** ✅ ULTIMATE (human in the loop)

**Decision criteria:**

| Verification Status | Automatic Action | Human Prompt |
|---------------------|------------------|--------------|
| **PASS** | Present for approval | "Plan verified. Approve execution? [Y/n]" |
| **FAIL** | Block | "Plan violates {property}. Reject or refine? [R/refine]" |
| **TIMEOUT** | Block | "Verification inconclusive. Manual inspection required." |
| **ERROR** | Block | "MC error. Do not proceed." |

**Approval token:**
- Format: JWT signed by human's private key
- Claims: `{plan_id, state_hash, timestamp, approved_by}`
- Expiry: 5 minutes (prevent replay attacks)

**Observability:**
- Log: Approval decision, reviewer identity, timestamp
- Metric: Approval rate, median review time

---

### Stage 6: Execution (Effectful, Dangerous)

**Input:** `Plan` + `AbstractState` + Approval token
**Output:** `ExecutionResult` (success/failure + final state)
**Module:** `io.executor.Executor.execute()`
**Trust Level:** ⚠️ CRITICAL (can mutate system)

**Substeps:**

1. **Token validation:** Verify JWT signature, check expiry
2. **State re-snapshot:** Ensure system hasn't changed since verification
   - If drift detected → Abort, re-run verification
3. **Dry-run mode** (if configured):
   - Simulate each command, predict state changes
   - Log predicted diff, exit without executing
4. **Live execution:**
   - For each `Command` in plan:
     a. **Pre-check:** Verify preconditions (e.g., user doesn't exist before useradd)
     b. **Execute:** Run via `subprocess.run()` with sanitized args
     c. **Log:** Append to audit trail (command, args, stdout, stderr, exit code)
     d. **Post-check:** Snapshot state, verify expected change occurred
     e. **Monitor check:** Run property checkers on new state
     f. **On failure:** Execute compensation chain in reverse order
5. **Final snapshot:** Capture end state
6. **Return result:** `ExecutionResult` with audit trail

**Failure modes:**
- **Command fails:** Run compensations, return partial success
- **Property violation detected:** Abort, run compensations, alert human
- **State drift:** Abort, log discrepancy, return error
- **Compensation fails:** Escalate to human, log system state

**Observability:**
- Log: Every executed command, full audit trail
- Metric: Success rate, rollback frequency, execution time

**Performance:** Varies by plan (1s to 60s)

---

### Stage 7: Post-Execution Monitoring (Effectful, Read-Only)

**Input:** `ExecutionResult` + `[Property]`
**Output:** Monitoring report (pass/violation)
**Module:** `io.monitor.Monitor.check_state()`
**Trust Level:** ✅ HIGH (safety net)

**Substeps:**

1. **Snapshot:** Capture final state (redundant with Stage 6 final snapshot)
2. **Property check:** Run all properties over final state
3. **Diff analysis:** Compare predicted final state vs. actual
4. **Violation handling:**
   - If violation → Page human, log incident
   - If drift → Warn, log for retrospective analysis
5. **Report generation:** Markdown summary of changes + property status

**Observability:**
- Log: Property check results, any violations
- Metric: Violation rate, drift magnitude

---

## 2. Pipeline Orchestration

### 2.1 Main Coordinator

```python
from typing import Literal

class PipelineResult(BaseModel):
    status: Literal["SUCCESS", "REJECTED", "ERROR"]
    stage_reached: str  # E.g., "Stage 4: Model Checking"
    plan: Optional[Plan]
    verification_result: Optional[VerificationResult]
    execution_result: Optional[ExecutionResult]
    error: Optional[str]


class VerificationPipeline:
    """Orchestrates the end-to-end pipeline."""

    def __init__(
        self,
        planner: PlannerAgent,
        compiler: TLACompiler,
        model_checker: ModelChecker,
        executor: Executor,
        monitor: Monitor,
        dry_run: bool = True
    ):
        self.planner = planner
        self.compiler = compiler
        self.model_checker = model_checker
        self.executor = executor
        self.monitor = monitor
        self.dry_run = dry_run

    def run(
        self,
        goal: str,
        constraints: list[str],
        properties: list[str]
    ) -> PipelineResult:
        """
        Execute the full pipeline.

        Args:
            goal: Natural language goal
            constraints: Safety constraints
            properties: Property names to check

        Returns:
            PipelineResult with status and artifacts
        """
        try:
            # Stage 0: Synthesis
            state = capture_state()
            plan = self.planner.synthesize_plan(goal, state, constraints)

            # Stage 1: Validation
            validated_plan = parse_plan_yaml(serialize_plan(plan))

            # Stage 2: Already done (state captured)

            # Stage 3: Compilation
            spec_path = Path(f"/tmp/bbmc-{plan.intent[:20]}.tla")
            props = [get_property(p) for p in properties]
            self.compiler.compile(validated_plan, state, props, spec_path)

            # Stage 4: Model Checking
            verification_result = self.model_checker.check(spec_path, timeout_ms=60000)

            if verification_result.status != "PASS":
                return PipelineResult(
                    status="REJECTED",
                    stage_reached="Stage 4: Model Checking",
                    verification_result=verification_result,
                    error=f"Verification failed: {verification_result.status}"
                )

            # Stage 5: Human Gate
            approval = self._prompt_human_approval(plan, verification_result)
            if not approval:
                return PipelineResult(
                    status="REJECTED",
                    stage_reached="Stage 5: Human Gate",
                    error="Human rejected plan"
                )

            # Stage 6: Execution
            execution_result = self.executor.execute(
                validated_plan,
                state,
                approval_token=approval
            )

            # Stage 7: Monitoring
            monitor_result = self.monitor.check_state(execution_result.final_state)
            if monitor_result:
                raise PropertyViolation(
                    monitor_result.property_name,
                    0,
                    [execution_result.final_state]
                )

            return PipelineResult(
                status="SUCCESS",
                stage_reached="Stage 7: Monitoring",
                plan=validated_plan,
                verification_result=verification_result,
                execution_result=execution_result
            )

        except Exception as e:
            return PipelineResult(
                status="ERROR",
                stage_reached="Unknown",
                error=str(e)
            )

    def _prompt_human_approval(
        self,
        plan: Plan,
        verification: VerificationResult
    ) -> Optional[str]:
        """Prompt human for approval, return JWT token or None."""
        print(f"\n{'='*60}")
        print(f"PLAN: {plan.intent}")
        print(f"VERIFICATION: {verification.status}")
        print(f"{'='*60}\n")
        print(serialize_plan(plan))
        print(f"\n{'='*60}")

        response = input("Approve execution? [Y/n]: ").strip().lower()
        if response in ('y', 'yes', ''):
            # Generate JWT token (simplified)
            return "APPROVED_TOKEN_PLACEHOLDER"
        return None
```

### 2.2 CLI Interface

```bash
# Dry-run mode (default)
bbmc plan "Ensure nginx is running and port 443 open" \
  --properties never_lock_out_admin,no_unapproved_open_ports \
  --dry-run

# Live execution (requires approval)
bbmc plan "Add user alice to sudoers" \
  --properties never_lock_out_admin \
  --live

# Batch mode with BashBench task
bbmc bashbench 574105 --dry-run
```

---

## 3. Error Recovery & Refinement Loop

### 3.1 Refinement on FAIL

When Stage 4 returns `FAIL`, invoke `RefinerAgent`:

```python
def refine_on_failure(
    original_plan: Plan,
    verification_result: VerificationResult,
    max_iterations: int = 3
) -> Optional[Plan]:
    """
    Attempt to refine a failed plan.

    Returns:
        Refined plan that passes verification, or None if unable to fix
    """
    current_plan = original_plan
    for i in range(max_iterations):
        if verification_result.status == "PASS":
            return current_plan

        # Extract counterexample
        if not verification_result.counterexample:
            return None  # Cannot refine without counterexample

        # Invoke refiner agent
        refiner = RefinerAgent()
        refined_plan = refiner.refine_plan(
            current_plan,
            verification_result.counterexample,
            violated_property="extracted from result"
        )

        # Re-verify
        state = capture_state()
        spec_path = Path(f"/tmp/bbmc-refined-{i}.tla")
        compiler.compile(refined_plan, state, props, spec_path)
        verification_result = model_checker.check(spec_path)

        current_plan = refined_plan

    return None  # Exhausted retries
```

### 3.2 State Drift Handling

If Stage 6 detects state drift:

1. **Abort current execution**
2. **Snapshot drifted state**
3. **Compute diff:** `old_state` vs. `new_state`
4. **Log incident:** Include diff, time elapsed
5. **Prompt human:** "System changed during verification. Re-run? [Y/n]"
6. **If yes:** Start pipeline from Stage 2 with new state

---

## 4. Performance Budget

| Stage | Target | Timeout | Retry |
|-------|--------|---------|-------|
| 0: Synthesis | <5s | 30s | 2x |
| 1: Validation | <1ms | N/A | None |
| 2: Snapshot | <2s | 10s | 1x |
| 3: Compilation | <100ms | 5s | None |
| 4: Model Checking | <10s | 60s | None |
| 5: Human Gate | N/A | 5min | N/A |
| 6: Execution | <30s | 120s | None (compensate instead) |
| 7: Monitoring | <1s | 5s | 1x |
| **Total (no human)** | <48s | 232s | - |

**Design philosophy:** Favor **fast feedback** over exhaustive search. If model checking takes >10s, the plan is likely too complex or the bounds are too large.

---

## 5. Observability & Telemetry

### 5.1 Structured Logging

Every stage logs to JSON with schema:

```json
{
  "timestamp": "2025-10-17T13:45:00Z",
  "stage": "Stage 4: Model Checking",
  "plan_id": "abc123",
  "status": "PASS",
  "duration_ms": 8234,
  "metadata": {
    "properties_checked": ["never_lock_out_admin"],
    "spec_size_lines": 127
  }
}
```

### 5.2 Metrics (Prometheus format)

```
bbmc_pipeline_runs_total{stage="model_checking", status="pass"} 42
bbmc_pipeline_runs_total{stage="model_checking", status="fail"} 3
bbmc_pipeline_duration_seconds{stage="model_checking", quantile="0.95"} 9.2
bbmc_plan_commands_count{cmd="useradd"} 15
bbmc_property_violations_total{property="never_lock_out_admin"} 0
```

### 5.3 Audit Trail Schema

Every execution produces an immutable audit log:

```json
{
  "plan_id": "abc123",
  "approved_by": "alice@example.com",
  "approval_token": "eyJhbGc...",
  "execution_start": "2025-10-17T13:50:00Z",
  "execution_end": "2025-10-17T13:50:15Z",
  "commands_executed": [
    {
      "step": 1,
      "cmd": "useradd",
      "args": {"name": "bob"},
      "exit_code": 0,
      "stdout": "",
      "stderr": ""
    }
  ],
  "final_state_hash": "sha256:abcdef...",
  "properties_checked": {
    "never_lock_out_admin": "PASS"
  }
}
```

---

## 6. Security Considerations

### 6.1 Threat Model

| Threat | Mitigation |
|--------|------------|
| Malicious agent generates harmful plan | Allowlist + model checking + human gate |
| State snapshot poisoned | Signature verification, compare with last known good |
| Approval token forged | JWT with private key signing, short expiry |
| Compensation chain bypassed | Executor enforces rollback, logged immutably |
| Property checker bypassed | Monitor runs independently post-execution |
| Apalache compromised (supply chain) | Pin Docker image SHA, verify signatures |

### 6.2 Least Privilege

- **Pipeline runner:** Runs as unprivileged user, escalates only for specific commands via `sudo`
- **Snapshot tool:** Read-only access, no write permissions
- **Executor:** Uses `sudo` allowlist (only specific commands can be run as root)
- **Audit logger:** Append-only, separate process/VM

---

## 7. Future Enhancements

### 7.1 Distributed Execution

- **Problem:** Multi-node plans (e.g., deploy across 3 VMs)
- **Solution:** Extend `Plan` with node selectors, run pipeline per-node, use distributed consensus (Raft) for coordination

### 7.2 Incremental Verification

- **Problem:** Re-verifying entire plan after small change is slow
- **Solution:** Cache intermediate states, reuse verification results for unchanged sub-plans

### 7.3 Proof-Carrying Plans

- **Problem:** Trusting Apalache (external tool)
- **Solution:** Extract proof certificates from Apalache, verify independently

---

*End of VERIFICATION-PIPELINE.md.*

The pipeline is a **theorem prover for system changes**. Each stage sharpens the argument until only safe mutations remain.
