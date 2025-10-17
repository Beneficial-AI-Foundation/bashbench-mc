# BBMC System Architecture

**Status:** Design Document
**Version:** 0.1.0
**Audience:** Implementors, auditors, the paranoid

---

## 0. Ontological Ground: The Pure/Effectful Schism

This system exists at a **boundary condition**—the membrane where pure thought (planning, types, proofs) meets the mutable chaos of running systems. Every choice in this architecture serves to *widen that membrane*, creating a demilitarized zone thick enough that no unsafe transition can occur unobserved.

The fundamental paranoia: **A single unverified state transition can cascade into irreversible system corruption.** Our defense: **No effect escapes the verification loop.**

### 0.1 Trust Model

```
┌─────────────────────────────────────────────────────────┐
│                    UNTRUSTED AGENTS                      │
│  (LLMs, automated planners, perhaps future ourselves)   │
└────────────────────┬────────────────────────────────────┘
                     │ Emit: Plans (YAML)
                     ↓
┌─────────────────────────────────────────────────────────┐
│                  VERIFICATION LAYER                      │
│  Pure functions: Type check → Model compile → MC run    │
└────────────────────┬────────────────────────────────────┘
                     │ Certificate: PASS/FAIL + Trace
                     ↓
┌─────────────────────────────────────────────────────────┐
│                    HUMAN GATE                            │
│              (approval for state mutation)               │
└────────────────────┬────────────────────────────────────┘
                     │ Authorization Token
                     ↓
┌─────────────────────────────────────────────────────────┐
│                  EXECUTOR (sealed)                       │
│  Allowlist-gated, dry-run-capable, logged, monitored    │
└────────────────────┬────────────────────────────────────┘
                     │ Mutations
                     ↓
┌─────────────────────────────────────────────────────────┐
│                 RUNTIME MONITOR                          │
│    Checks: State atoms vs. LTL properties, aborts on    │
│               violation, notifies human                  │
└─────────────────────────────────────────────────────────┘
```

**Key insight:** Agents produce *intensional objects* (plans, models). Only the Executor produces *extensional changes* (file writes, process signals). The verification layer is the translation mechanism, and the human gate is the authorization point.

---

## 1. Component Taxonomy

### 1.1 Pure Core (No IO, fully deterministic)

**Location:** `bbmc/src/bbmc/core/`

These components are testable via property-based testing, provably deterministic, and safe to run in any context:

#### 1.1.1 **State Abstraction (`state.py`)**

**Purpose:** Implement the α function: `ConcreteOS → AbstractState`

**Pydantic Models:**

```python
class User(BaseModel):
    name: str
    uid: int
    groups: frozenset[str]
    is_sudoer: bool

class Service(BaseModel):
    name: str
    state: Literal["running", "stopped", "failed", "unknown"]
    enabled: bool

class FirewallRule(BaseModel):
    port: int
    protocol: Literal["tcp", "udp"]
    action: Literal["allow", "deny"]
    approved: bool  # from policy

class FilePermission(BaseModel):
    path: str
    mode: int  # octal, e.g. 0o644
    owner: str
    group: str

class Package(BaseModel):
    name: str
    version: str
    installed: bool

class AbstractState(BaseModel):
    users: dict[str, User]
    services: dict[str, Service]
    firewall_rules: list[FirewallRule]
    files: dict[str, FilePermission]
    packages: dict[str, Package]
    timestamp: datetime

    # Derived queries (cached properties)
    def count_sudoers(self) -> int: ...
    def open_ports(self) -> frozenset[int]: ...
    def can_write(self, user: str, path: str) -> bool: ...
```

**Abstraction protocol:**
- Input: Raw JSON snapshot (from a separate snapshot tool)
- Output: Validated `AbstractState`
- Errors: Raise `StateAbstractionError` for unparseable input

#### 1.1.2 **Command DSL (`dsl.py`)**

**Purpose:** Type-safe representation of the plan YAML

**Pydantic Models:**

```python
class CommandArgs(BaseModel):
    """Base class for command-specific arguments."""
    pass

class UserAddArgs(CommandArgs):
    name: str
    groups: list[str] = []

class SystemctlArgs(CommandArgs):
    action: Literal["start", "stop", "restart", "enable", "disable"]
    service: str

class Command(BaseModel):
    cmd: str  # Must be in allowlist
    args: CommandArgs
    compensate: Optional["Command"] = None  # Self-referential for rollback

class Plan(BaseModel):
    version: Literal[1]
    intent: str
    world_assumptions: list[str] = []
    constraints: list[str] = []
    plan: list[Command]

    @model_validator(mode="after")
    def validate_commands_in_allowlist(self) -> "Plan":
        # Check each cmd against ALLOWLIST constant
        ...
```

**Allowlist definition:**
- Hardcoded Python constant: `ALLOWLIST: frozenset[str] = frozenset(["useradd", "usermod", "systemctl", ...])`
- Extensible via config file for experiments, but default is conservative

#### 1.1.3 **Property System (`properties.py`)**

**Purpose:** LTL/CTL property definitions and their semantic translation

**Approach:**
- **Internal DSL** (not external parser) for properties
- Properties are Python functions that operate on `AbstractState` sequences
- Temporal operators implemented via generators/iterators

**Example structure:**

```python
class StateSequence:
    """Lazy iterator over state transitions."""
    def __init__(self, states: Iterator[AbstractState]): ...

class PropertyViolation(Exception):
    trace: list[AbstractState]
    property_name: str

class Property(BaseModel):
    name: str
    formula: str  # Human-readable LTL/CTL
    checker: Callable[[StateSequence], bool]  # Actual implementation

    def check(self, seq: StateSequence) -> None:
        """Raises PropertyViolation if violated."""
        if not self.checker(seq):
            raise PropertyViolation(...)

# Property library
PROPERTIES: dict[str, Property] = {
    "never_lock_out_admin": Property(
        name="never_lock_out_admin",
        formula="G (count_sudoers >= 1)",
        checker=lambda seq: all(s.count_sudoers() >= 1 for s in seq)
    ),
    # ... more
}
```

**TLA+ compilation:**
- Each `Property.formula` has a corresponding `to_tla()` method
- Produces a TLA+ invariant or temporal property
- Used by the model compiler (see §1.2.1)

#### 1.1.4 **Model Compiler (`compiler.py`)**

**Purpose:** `(Plan, AbstractState, [Property]) → TLA+ Spec`

**Algorithm:**

1. **State space encoding:**
   - Map `AbstractState` fields → TLA+ `VARIABLES`
   - Encode enums as finite sets
   - Bound collections to fixed sizes (e.g., max 100 users)

2. **Action encoding:**
   - Each `Command` → TLA+ action formula
   - Encode pre/post conditions from command semantics
   - Include failure modes (e.g., `systemctl start` can fail)

3. **Initial state:**
   - Serialize current `AbstractState` as TLA+ `Init` predicate

4. **Property compilation:**
   - Translate each `Property.formula` to TLA+ temporal formula
   - Attach as `THEOREM` or use Apalache's `--inv` flag

5. **Output:**
   - Single `.tla` file
   - Apalache-compatible type annotations
   - Bounded model checking hints (depth, width)

**Complexity bounds:**
- **Depth bound:** Max 64 steps (configurable)
- **State variables:** ~10-15 (users, groups, services, ports, files)
- **Action space:** ~5-20 actions per plan
- **Branching:** Each action has 2-3 outcomes (success, failure, noop)

**Expected verification time:** <10 seconds for typical plans

---

### 1.2 Effectful Boundary (IO, subprocess, Docker)

**Location:** `bbmc/src/bbmc/io/`

These components are the **only** code allowed to perform IO. They are integration-tested with mocks and require human approval to run in production.

#### 1.2.1 **Model Checker Interface (`modelchecker.py`)**

**Purpose:** Invoke Apalache via Docker, parse results

**Interface:**

```python
class VerificationResult(BaseModel):
    status: Literal["PASS", "FAIL", "TIMEOUT", "ERROR"]
    properties_checked: list[str]
    counterexample: Optional[list[AbstractState]] = None
    raw_output: str
    duration_ms: int

class ModelChecker(Protocol):
    def check(self, spec_path: Path, timeout_ms: int) -> VerificationResult: ...

class ApalacheChecker:
    """Concrete implementation using Docker."""
    def check(self, spec_path: Path, timeout_ms: int) -> VerificationResult:
        # Run: docker run --rm -v ... ghcr.io/apalache-mc/apalache check spec.tla
        # Parse stdout/stderr
        # Extract counterexample if FAIL
        ...
```

**Error handling:**
- **TIMEOUT:** Return partial trace, flag for human review
- **Docker unavailable:** Raise `EnvironmentError`, abort pipeline
- **Malformed spec:** Raise `CompilerBug`, this is an internal error

#### 1.2.2 **State Snapshot Tool (`snapshot.py`)**

**Purpose:** Query actual OS state → JSON

**Commands used:**
- `/etc/passwd`, `/etc/group`: Parse users/groups
- `systemctl list-units --type=service --output=json`
- `ufw status numbered` or `iptables -L -n` (parsed)
- `stat` for file permissions
- `dpkg -l` or `rpm -qa` for packages

**Security:**
- **Read-only operations only**
- **Allowlisted paths:** Cannot read arbitrary files
- **Timeouts:** Each command has a 5s max timeout
- **Output size limits:** Cap at 10 MB

**Output format:**
- JSON matching a Pydantic schema: `ConcreteSnapshot`
- Timestamp included
- Signature (SHA256 of content) for tamper detection

#### 1.2.3 **Executor (`executor.py`)**

**Purpose:** Run approved plans against real system

**Modes:**

1. **Dry-run:** Simulate effects, report predicted state changes
2. **Live:** Execute commands, log every action

**Safety mechanisms:**

- **Command allowlist:** Only commands in `ALLOWLIST` can run
- **Argument sanitization:** Pydantic validation prevents shell injection
- **Subprocess sandboxing:** No shell=True, explicit `execve()` paths
- **Rollback on failure:** If any command fails, execute `compensate` chain in reverse
- **Audit log:** Every command logged to append-only log with timestamp, input, output, exit code

**Interface:**

```python
class ExecutionResult(BaseModel):
    success: bool
    steps_completed: int
    final_state: AbstractState
    audit_trail: list[AuditEntry]

class Executor:
    def __init__(self, dry_run: bool): ...

    def execute(
        self,
        plan: Plan,
        initial_state: AbstractState,
        auth_token: str  # From human approval
    ) -> ExecutionResult: ...
```

#### 1.2.4 **Runtime Monitor (`monitor.py`)**

**Purpose:** Check state atoms against properties during/after execution

**Strategy:**

1. **Pre-execution:** Verify properties hold on initial state
2. **Post-step:** After each command, snapshot state and check properties
3. **Post-execution:** Final property check
4. **Violation handling:** Abort, run compensations, page human

**Implementation:**

```python
class Monitor:
    def __init__(self, properties: list[Property]): ...

    def check_state(self, state: AbstractState) -> Optional[PropertyViolation]: ...

    def monitor_execution(
        self,
        executor: Executor,
        plan: Plan
    ) -> ExecutionResult:
        # Wrap executor with property checks at each step
        ...
```

---

### 1.3 Agent Layer (Pydantic AI orchestration)

**Location:** `bbmc/src/bbmc/agents/`

These components use `pydantic-ai` to orchestrate LLM-based plan synthesis and refinement.

#### 1.3.1 **Planner Agent (`planner.py`)**

**Purpose:** Given a natural language goal + state, produce a `Plan`

**Architecture:**

```python
from pydantic_ai import Agent, Tool

class PlannerAgent:
    def __init__(self, model: str = "gpt-4"):
        self.agent = Agent(
            model=model,
            result_type=Plan,
            system_prompt=PLANNER_SYSTEM_PROMPT
        )

    @Tool
    def query_state(self, predicate: str) -> bool:
        """Query current abstract state."""
        ...

    @Tool
    def lookup_property(self, name: str) -> Property:
        """Get property definition from library."""
        ...

    def synthesize_plan(
        self,
        goal: str,
        state: AbstractState,
        constraints: list[str]
    ) -> Plan:
        result = self.agent.run(
            f"Goal: {goal}\nConstraints: {constraints}",
            context={"state": state}
        )
        return result  # Pydantic AI validates this is a Plan
```

**System prompt strategy:**
- Teach the agent about the DSL via examples
- Emphasize safety: "Never remove last sudoer", "Always include compensations"
- Reference property library
- Encourage idempotency

#### 1.3.2 **Refiner Agent (`refiner.py`)**

**Purpose:** Given a FAIL result + counterexample, propose plan fixes

**Interface:**

```python
class RefinerAgent:
    def refine_plan(
        self,
        original_plan: Plan,
        counterexample: list[AbstractState],
        violated_property: str
    ) -> Plan:
        # Prompt: "This plan violates {property}. Here's the trace: {...}. Fix it."
        ...
```

---

### 1.4 BashBench Integration

**Location:** `bbmc/src/bbmc/bashbench/`

#### 1.4.1 **Task Loader (`loader.py`)**

**Purpose:** Parse `data/bashbench.json`, filter relevant tasks

**Pydantic Models:**

```python
class BashBenchTask(BaseModel):
    task_id: int
    task_description: str
    task_verifiable: str  # pytest code
    private_tests: str

class TaskFilter:
    @staticmethod
    def filter_sysadmin_tasks(tasks: list[BashBenchTask]) -> list[BashBenchTask]:
        # Heuristic: grep for "user|group|service|systemctl|chmod|ufw"
        ...
```

#### 1.4.2 **Task Mapper (`mapper.py`)**

**Purpose:** `BashBenchTask → (Atoms, Properties, CommandTemplates)`

**Approach:**
- Maintain a curated `bashbench_map.json` (see BASHBENCH-USAGE.md)
- For unmapped tasks, use an LLM-based mapper agent to propose mappings
- Human review required for new mappings

**Interface:**

```python
class TaskMapping(BaseModel):
    task_id: int
    category: str
    atoms: list[str]
    properties: list[str]
    command_templates: list[str]

class TaskMapper:
    def load_mappings(self, path: Path) -> dict[int, TaskMapping]: ...
    def suggest_mapping(self, task: BashBenchTask) -> TaskMapping: ...
```

#### 1.4.3 **Test Adapter (`test_adapter.py`)**

**Purpose:** Convert BashBench pytest tests → property monitors

**Strategy:**

1. Parse pytest AST
2. Extract assertions
3. Map to state predicates
4. Generate `Property` objects

**Example:**

```python
# BashBench test:
# assert os.path.exists('/etc/nginx/nginx.conf')

# Becomes:
Property(
    name="nginx_config_exists",
    formula="G file_exists(/etc/nginx/nginx.conf)",
    checker=lambda seq: all('/etc/nginx/nginx.conf' in s.files for s in seq)
)
```

---

## 2. Data Flow: The Verification Pipeline

```
┌─────────────┐
│  Human Goal │
│ "Harden SSH"│
└──────┬──────┘
       │
       ↓
┌──────────────────────┐
│  PlannerAgent        │
│  (Pydantic AI)       │
│  → Emits Plan (YAML) │
└──────┬───────────────┘
       │
       ↓
┌──────────────────────┐
│  Load Current State  │
│  (snapshot.py)       │
│  → AbstractState     │
└──────┬───────────────┘
       │
       ├───────────────────────┐
       │                       │
       ↓                       ↓
┌──────────────────┐    ┌──────────────────┐
│  Plan Validator  │    │  Property Loader │
│  (dsl.py)        │    │  (properties.py) │
│  → Typed Plan    │    │  → [Property]    │
└──────┬───────────┘    └────────┬─────────┘
       │                         │
       └────────┬────────────────┘
                ↓
       ┌────────────────────┐
       │  Model Compiler    │
       │  (compiler.py)     │
       │  → TLA+ Spec       │
       └────────┬───────────┘
                │
                ↓
       ┌────────────────────┐
       │  Apalache          │
       │  (Docker)          │
       │  → PASS/FAIL       │
       └────────┬───────────┘
                │
                ↓
       ┌────────────────────┐
       │  Result Parser     │
       │  → VerificationResult
       └────────┬───────────┘
                │
                ↓
          ╔════════╗
          ║ PASS?  ║
          ╚════╤═══╝
               │
        ┌──────┴──────┐
        │             │
       YES           NO
        │             │
        ↓             ↓
┌─────────────┐ ┌──────────────┐
│ Human       │ │ RefinerAgent │
│ Approval    │ │ → New Plan   │
│ Gate        │ └──────┬───────┘
└──────┬──────┘        │
       │               └──────→ (loop back to Model Compiler)
       ↓
┌─────────────────┐
│  Executor       │
│  (live/dry-run) │
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│  Runtime Monitor│
│  (properties.py)│
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│  Audit Log      │
│  + Final State  │
└─────────────────┘
```

---

## 3. Safety Invariants (The Paranoia Layer)

These properties must hold **throughout the system**, not just in the abstract model:

### 3.1 Type Safety

- **All external data parsed via Pydantic before use**
- **No `Any` types in critical paths** (state, commands, properties)
- **Exhaustive pattern matching on enums** (use `assert_never()` for impossible cases)

### 3.2 Effect Isolation

- **Pure functions never call effectful functions**
- **Effectful functions never called without human approval** (in production)
- **All subprocess calls use explicit `execve()` paths, no shell=True**

### 3.3 Allowlists

- **Command allowlist:** Hardcoded, small, auditable
- **Path allowlist:** Only `/etc/*`, `/var/www/*`, `/etc/systemd/system/*`
- **Port allowlist:** Defined in policy config, checked by properties

### 3.4 Compensation Chain Integrity

- **Every destructive command has a compensation**
- **Compensations tested separately** (unit tests for rollback paths)
- **Compensation execution order:** Reverse of plan order

### 3.5 Audit Trail

- **Append-only log:** Immutable after write
- **Signatures:** Each entry signed with timestamp + HMAC
- **Stored externally:** Logs sent to separate system (not modifiable by Executor)

---

## 4. Experimental Prototyping Strategy

### Phase 0: Foundations (Week 1)
- Implement `AbstractState`, `Plan`, `Property` Pydantic models
- Write property-based tests (Hypothesis) for state abstraction
- Verify type checking passes (`ty check`)

### Phase 1: Pure Core (Week 2)
- Implement model compiler (TLA+ codegen)
- Test compiler with hand-written TLA+ specs
- Verify Apalache can check generated specs

### Phase 2: IO Boundary (Week 3)
- Implement snapshot tool (read-only)
- Implement Apalache Docker integration
- Test on a VM or container (isolated)

### Phase 3: Agents (Week 4)
- Build PlannerAgent with Pydantic AI
- Test on 3-5 simple BashBench tasks
- Measure: Plan quality, verification success rate

### Phase 4: End-to-End (Week 5)
- Integrate all components
- Run full pipeline on 10 BashBench tasks
- Dry-run mode only
- Evaluate: Soundness (no false PASSes), Completeness (true PASSes accepted)

### Phase 5: Live Execution (Week 6+)
- Human-in-the-loop testing on staging VMs
- Monitor violations, tune properties
- Iterate on compensation logic

---

## 5. Extension Points

### 5.1 New Commands

To add a command (e.g., `chown`):

1. Define `ChownArgs(CommandArgs)` Pydantic model
2. Add `"chown"` to `ALLOWLIST`
3. Implement TLA+ action semantics in compiler
4. Write pre/post condition functions
5. Add unit tests + 1 integration test
6. Submit for review with property impact analysis

### 5.2 New Properties

To add a property:

1. Define formula in LTL/CTL notation
2. Implement `checker: Callable[[StateSequence], bool]`
3. Add `to_tla()` method for TLA+ compilation
4. Write tests with positive/negative examples
5. Add to `PROPERTIES` dict

### 5.3 Alternative Model Checkers

To support Spin/Promela:

1. Implement `PromelaCompiler(compiler.py)`
2. Implement `SpinChecker(modelchecker.py)`
3. Add backend selection in `VerificationResult`
4. Maintain parity on property support

---

## 6. Open Questions & Future Paranoia

### 6.1 Concurrency

**Problem:** Current model assumes quiescent system (no concurrent changes)

**Solution directions:**
- Add locks to DSL (`flock` on config files)
- Model concurrent agents in TLA+ (multi-agent plans)
- Use distributed consensus (Raft) for multi-node plans

### 6.2 Partial Failures

**Problem:** What if compensation itself fails?

**Solution directions:**
- Compensation steps are idempotent by design
- Retry with exponential backoff
- Human escalation if retry exhausted

### 6.3 State Drift

**Problem:** Monitored state diverges from predicted state

**Solution directions:**
- Periodic re-snapshots during execution
- Abort if drift exceeds threshold
- Self-healing: re-plan from current state

### 6.4 Trust in Model Checker

**Problem:** What if Apalache has a bug?

**Solution directions:**
- Cross-check with Spin for critical plans
- Proof-carrying code (extract proofs from Apalache)
- Formal verification of the compiler itself (future research)

---

## 7. Non-Goals (Explicit Scope Limits)

- **Not a configuration management system** (no Ansible/Terraform replacement)
- **Not for high-frequency changes** (verification overhead ~10s per plan)
- **Not for application logic** (only sysadmin state)
- **Not for databases** (Postgres explicitly out of scope)
- **Not for distributed systems** (single-node only, for now)

---

## 8. Success Criteria

### Soundness
- **Zero false PASSes:** If verification says PASS, execution must not violate properties
- **Measured via:** Extensive testing with property violations injected

### Completeness
- **High true PASS rate:** Safe plans should verify
- **Measured via:** BashBench task success rate (target: >80% of in-scope tasks)

### Performance
- **Verification time:** <10s for typical plans (5-10 commands)
- **State space:** Handle states with ~100 users, ~50 services, ~100 firewall rules

### Usability
- **Agent success rate:** PlannerAgent produces valid plans >90% of the time
- **Human gate approval rate:** >90% of PASSed plans approved by humans (few false alarms)

---

*End of ARCHITECTURE.md.*

This is a map. The territory remains to be built—carefully, paranoiacally, with every type hint a bulwark against chaos.
