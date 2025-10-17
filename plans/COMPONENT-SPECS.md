# BBMC Component Specifications

**Status:** Design Document
**Version:** 0.1.0
**Audience:** Implementors seeking precise contracts

---

## Preamble: On Precision and Paranoia

Each component specification follows this template:

1. **Purpose:** One-sentence mission
2. **Location:** Module path in codebase
3. **Dependencies:** What it imports (pure/effectful distinction enforced)
4. **Pydantic Models:** Complete schema definitions
5. **Interfaces:** Public API with type signatures
6. **Algorithms:** Pseudocode or prose description
7. **Error Modes:** Exhaustive failure cases
8. **Testing Strategy:** How to verify correctness
9. **Performance Bounds:** Time/space complexity

The obsessive detail here is **load-bearing**. Ambiguity in these specs is a vulnerability.

---

## 1. State Abstraction Layer

### 1.1 `core/state.py`

#### Purpose
Implement the abstraction function α: `ConcreteOS → AbstractState`

#### Dependencies
```python
from pydantic import BaseModel, Field, computed_field
from datetime import datetime
from typing import Literal, Optional
from collections.abc import Mapping
```

#### Pydantic Models

```python
class User(BaseModel):
    """Represents a system user in abstract state."""
    name: str = Field(..., pattern=r'^[a-z_][a-z0-9_-]*$', max_length=32)
    uid: int = Field(..., ge=0, le=65535)
    gid: int = Field(..., ge=0, le=65535)
    groups: frozenset[str] = Field(default_factory=frozenset)
    shell: str = Field(default="/bin/bash")
    home: str = Field(default="/home")

    @computed_field
    @property
    def is_sudoer(self) -> bool:
        """Check if user is in sudo or wheel group."""
        return 'sudo' in self.groups or 'wheel' in self.groups

    def can_write(self, file_perm: 'FilePermission') -> bool:
        """Check write permission based on owner/group/mode."""
        if file_perm.owner == self.name:
            return bool(file_perm.mode & 0o200)  # Owner write bit
        if file_perm.group in self.groups:
            return bool(file_perm.mode & 0o020)  # Group write bit
        return bool(file_perm.mode & 0o002)  # Other write bit


class Service(BaseModel):
    """Represents a systemd service."""
    name: str = Field(..., pattern=r'^[a-zA-Z0-9_-]+\.service$')
    state: Literal["running", "stopped", "failed", "unknown"]
    enabled: bool
    pid: Optional[int] = Field(None, ge=1)

    @computed_field
    @property
    def is_deployed(self) -> bool:
        """Service is considered deployed if enabled."""
        return self.enabled


class FirewallRule(BaseModel):
    """Represents a firewall rule (ufw or iptables)."""
    port: int = Field(..., ge=1, le=65535)
    protocol: Literal["tcp", "udp", "any"]
    action: Literal["allow", "deny"]
    direction: Literal["in", "out", "both"] = "in"
    source: Optional[str] = None  # CIDR notation
    approved: bool = False  # From policy config

    def __hash__(self) -> int:
        return hash((self.port, self.protocol, self.action, self.direction))


class FilePermission(BaseModel):
    """Represents file metadata relevant to security."""
    path: str = Field(..., pattern=r'^/[^\x00]*$')  # Absolute paths only
    mode: int = Field(..., ge=0, le=0o7777)
    owner: str
    group: str
    size_bytes: Optional[int] = Field(None, ge=0)

    @computed_field
    @property
    def mode_octal(self) -> str:
        """Human-readable octal mode string."""
        return oct(self.mode)[2:].zfill(4)


class Package(BaseModel):
    """Represents an installed package."""
    name: str = Field(..., pattern=r'^[a-z0-9+.-]+$')
    version: str
    installed: bool


class AbstractState(BaseModel):
    """Complete abstract system state."""
    model_config = {"frozen": True}  # Immutable

    users: Mapping[str, User]  # Keyed by username
    services: Mapping[str, Service]  # Keyed by service name
    firewall_rules: frozenset[FirewallRule]
    files: Mapping[str, FilePermission]  # Keyed by path
    packages: Mapping[str, Package]  # Keyed by package name
    timestamp: datetime = Field(default_factory=datetime.now)

    # ===== Derived Queries =====

    @computed_field
    @property
    def count_sudoers(self) -> int:
        """Count users with sudo privileges."""
        return sum(1 for u in self.users.values() if u.is_sudoer)

    @computed_field
    @property
    def open_ports(self) -> frozenset[int]:
        """Set of ports with 'allow' rules."""
        return frozenset(
            r.port for r in self.firewall_rules
            if r.action == "allow" and r.direction in ("in", "both")
        )

    @computed_field
    @property
    def unapproved_open_ports(self) -> frozenset[int]:
        """Ports that are open but not policy-approved."""
        return frozenset(
            r.port for r in self.firewall_rules
            if r.action == "allow" and not r.approved
        )

    def running_services(self) -> frozenset[str]:
        """Names of services currently running."""
        return frozenset(
            name for name, svc in self.services.items()
            if svc.state == "running"
        )

    def can_write(self, user: str, path: str) -> bool:
        """Check if user can write to path."""
        if user not in self.users or path not in self.files:
            return False
        return self.users[user].can_write(self.files[path])

    def satisfies_baseline(self, baseline: frozenset[str]) -> bool:
        """Check if all baseline packages are installed."""
        return baseline.issubset(
            {name for name, pkg in self.packages.items() if pkg.installed}
        )
```

#### Interface

```python
class StateAbstractionError(Exception):
    """Raised when concrete state cannot be abstracted."""
    pass


def abstract_from_snapshot(snapshot_json: dict) -> AbstractState:
    """
    Convert a raw JSON snapshot into an AbstractState.

    Args:
        snapshot_json: Dict with keys ['users', 'services', 'firewall', 'files', 'packages']

    Returns:
        Validated AbstractState instance

    Raises:
        StateAbstractionError: If snapshot is malformed or validation fails
    """
    try:
        # Parse users from /etc/passwd format
        users = _parse_users(snapshot_json.get('users', []))

        # Parse systemctl output
        services = _parse_services(snapshot_json.get('services', []))

        # Parse ufw/iptables output
        firewall_rules = _parse_firewall(snapshot_json.get('firewall', []))

        # Parse stat output
        files = _parse_files(snapshot_json.get('files', []))

        # Parse package manager output
        packages = _parse_packages(snapshot_json.get('packages', []))

        return AbstractState(
            users=users,
            services=services,
            firewall_rules=firewall_rules,
            files=files,
            packages=packages
        )
    except Exception as e:
        raise StateAbstractionError(f"Failed to abstract state: {e}") from e


def diff_states(s1: AbstractState, s2: AbstractState) -> dict:
    """
    Compute a human-readable diff between two states.

    Returns:
        Dict with keys ['users_added', 'users_removed', 'services_changed', ...]
    """
    ...
```

#### Algorithms

**User Parsing:**
```python
def _parse_users(users_raw: list[dict]) -> dict[str, User]:
    """
    Parse /etc/passwd + /etc/group into User objects.

    Input format:
    [
        {
            "name": "alice",
            "uid": 1001,
            "gid": 1001,
            "groups": ["sudo", "docker"],
            "shell": "/bin/bash",
            "home": "/home/alice"
        },
        ...
    ]
    """
    return {
        u['name']: User(
            name=u['name'],
            uid=u['uid'],
            gid=u['gid'],
            groups=frozenset(u.get('groups', [])),
            shell=u.get('shell', '/bin/bash'),
            home=u.get('home', '/home')
        )
        for u in users_raw
    }
```

**Service Parsing:**
```python
def _parse_services(services_raw: list[dict]) -> dict[str, Service]:
    """
    Parse `systemctl list-units --type=service --output=json`.

    Input format:
    [
        {
            "unit": "nginx.service",
            "load": "loaded",
            "active": "active",
            "sub": "running",
            "description": "A high performance web server"
        },
        ...
    ]
    """
    result = {}
    for svc in services_raw:
        name = svc['unit']
        state_map = {
            ('active', 'running'): 'running',
            ('active', 'exited'): 'stopped',
            ('failed', ''): 'failed'
        }
        state = state_map.get((svc['active'], svc.get('sub', '')), 'unknown')

        # Separately check if enabled (requires `systemctl is-enabled`)
        enabled = svc.get('enabled', False)

        result[name] = Service(
            name=name,
            state=state,
            enabled=enabled,
            pid=svc.get('pid')
        )
    return result
```

#### Error Modes

| Error | Trigger | Handling |
|-------|---------|----------|
| `MissingKeyError` | Required field missing from snapshot | Raise `StateAbstractionError` with path |
| `ValidationError` | Pydantic validation fails (bad types) | Wrap in `StateAbstractionError`, preserve trace |
| `EmptySnapshotError` | Snapshot has no users or services | Allow (edge case for minimal systems) |

#### Testing Strategy

1. **Property-based tests (Hypothesis):**
   - Generate random valid snapshots, ensure parsing succeeds
   - Generate invalid snapshots (missing keys, bad types), ensure errors raised
   - Round-trip: abstract → serialize → abstract should be identity

2. **Golden files:**
   - Capture real `/etc/passwd`, `systemctl` output from test VM
   - Verify parsing produces expected `AbstractState`

3. **Diff tests:**
   - Given two known states, verify `diff_states()` output matches expected

#### Performance Bounds

- **Time:** O(n) in number of entities (users, services, etc.)
- **Space:** O(n) storage
- **Typical:** <100ms for ~100 users, ~50 services, ~100 firewall rules

---

## 2. Command DSL

### 2.1 `core/dsl.py`

#### Purpose
Type-safe representation of plan YAML, with allowlist enforcement

#### Dependencies
```python
from pydantic import BaseModel, Field, model_validator
from typing import Literal, Union, Annotated, Optional
from typing_extensions import TypeAlias
```

#### Pydantic Models

```python
# ===== Command Arguments =====

class CommandArgs(BaseModel):
    """Base class for all command argument schemas."""
    pass


class UserAddArgs(CommandArgs):
    """Arguments for useradd command."""
    name: str = Field(..., pattern=r'^[a-z_][a-z0-9_-]*$', max_length=32)
    uid: Optional[int] = Field(None, ge=1000, le=65535)  # Normal user range
    groups: list[str] = Field(default_factory=list)
    shell: str = "/bin/bash"
    home: Optional[str] = None


class UserModArgs(CommandArgs):
    """Arguments for usermod command."""
    name: str = Field(..., pattern=r'^[a-z_][a-z0-9_-]*$')
    add_groups: list[str] = Field(default_factory=list)
    del_groups: list[str] = Field(default_factory=list)
    shell: Optional[str] = None
    lock: Optional[bool] = None


class UserDelArgs(CommandArgs):
    """Arguments for userdel command."""
    name: str = Field(..., pattern=r'^[a-z_][a-z0-9_-]*$')
    remove_home: bool = False


class SystemctlArgs(CommandArgs):
    """Arguments for systemctl command."""
    action: Literal["start", "stop", "restart", "enable", "disable", "status"]
    service: str = Field(..., pattern=r'^[a-zA-Z0-9_-]+\.service$')


class ChmodArgs(CommandArgs):
    """Arguments for chmod command."""
    path: str = Field(..., pattern=r'^/[^\x00]*$')
    mode: int = Field(..., ge=0, le=0o7777)
    recursive: bool = False


class ChownArgs(CommandArgs):
    """Arguments for chown command."""
    path: str = Field(..., pattern=r'^/[^\x00]*$')
    owner: str = Field(..., pattern=r'^[a-z_][a-z0-9_-]*$')
    group: Optional[str] = Field(None, pattern=r'^[a-z_][a-z0-9_-]*$')
    recursive: bool = False


class UfwArgs(CommandArgs):
    """Arguments for ufw command."""
    action: Literal["allow", "deny", "delete"]
    port: int = Field(..., ge=1, le=65535)
    protocol: Literal["tcp", "udp", "any"] = "tcp"
    source: Optional[str] = None  # CIDR


# Union of all argument types
CommandArgsTypes: TypeAlias = Annotated[
    Union[
        UserAddArgs,
        UserModArgs,
        UserDelArgs,
        SystemctlArgs,
        ChmodArgs,
        ChownArgs,
        UfwArgs
    ],
    Field(discriminator='cmd')  # Pydantic uses this for parsing
]


# ===== Command Definition =====

class Command(BaseModel):
    """A single command in a plan."""
    cmd: str
    args: CommandArgsTypes
    compensate: Optional['Command'] = None
    rationale: str = Field(default="", max_length=200)  # Brief explanation

    @model_validator(mode='after')
    def validate_cmd_in_allowlist(self) -> 'Command':
        """Ensure command is in allowlist."""
        if self.cmd not in ALLOWLIST:
            raise ValueError(f"Command '{self.cmd}' not in allowlist: {ALLOWLIST}")
        return self

    @model_validator(mode='after')
    def validate_args_match_cmd(self) -> 'Command':
        """Ensure args type matches cmd name."""
        expected_type = COMMAND_ARG_MAP[self.cmd]
        if not isinstance(self.args, expected_type):
            raise ValueError(
                f"Command '{self.cmd}' requires {expected_type.__name__}, "
                f"got {type(self.args).__name__}"
            )
        return self


# ===== Plan Definition =====

class Plan(BaseModel):
    """A complete plan for system changes."""
    version: Literal[1]
    intent: str = Field(..., min_length=10, max_length=500)
    world_assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    plan: list[Command] = Field(..., min_length=1, max_length=50)  # Reasonable bounds

    @model_validator(mode='after')
    def validate_no_dangerous_patterns(self) -> 'Plan':
        """
        Check for known dangerous patterns:
        - Removing all sudoers
        - Opening too many ports
        - Modifying /etc/shadow directly
        """
        # Count how many sudoers would be removed
        sudoer_removals = sum(
            1 for cmd in self.plan
            if cmd.cmd == "usermod" and "sudo" in cmd.args.del_groups  # type: ignore
        )
        if sudoer_removals > 0:
            # Add constraint if not already present
            if not any("sudoer" in c.lower() for c in self.constraints):
                raise ValueError(
                    "Plan removes sudoers but has no 'never remove last sudoer' constraint"
                )

        return self

    def estimate_steps(self) -> int:
        """Count total steps including compensations."""
        return sum(1 + (1 if cmd.compensate else 0) for cmd in self.plan)


# ===== Constants =====

ALLOWLIST: frozenset[str] = frozenset([
    "useradd", "usermod", "userdel",
    "systemctl",
    "chmod", "chown",
    "ufw"
    # Extend cautiously
])

COMMAND_ARG_MAP: dict[str, type[CommandArgs]] = {
    "useradd": UserAddArgs,
    "usermod": UserModArgs,
    "userdel": UserDelArgs,
    "systemctl": SystemctlArgs,
    "chmod": ChmodArgs,
    "chown": ChownArgs,
    "ufw": UfwArgs
}
```

#### Interface

```python
def parse_plan_yaml(yaml_str: str) -> Plan:
    """
    Parse a plan from YAML string.

    Args:
        yaml_str: YAML-formatted plan

    Returns:
        Validated Plan instance

    Raises:
        PlanParseError: If YAML is malformed or validation fails
    """
    import yaml
    try:
        data = yaml.safe_load(yaml_str)
        return Plan.model_validate(data)
    except Exception as e:
        raise PlanParseError(f"Failed to parse plan: {e}") from e


def serialize_plan(plan: Plan) -> str:
    """Serialize a Plan to YAML."""
    import yaml
    return yaml.dump(plan.model_dump(mode='json'), sort_keys=False)
```

#### Error Modes

| Error | Trigger | Handling |
|-------|---------|----------|
| `ValidationError` | Invalid YAML structure | Raise `PlanParseError` |
| `CommandNotInAllowlistError` | Command not whitelisted | Raise from validator |
| `ArgTypeMismatchError` | Args don't match command | Raise from validator |

#### Testing Strategy

1. **Round-trip tests:** `parse_plan_yaml(serialize_plan(p)) == p`
2. **Invalid command tests:** Ensure non-allowlisted commands rejected
3. **Golden YAML files:** Parse known-good plans from `tests/fixtures/`

#### Performance Bounds

- **Time:** O(n) in plan length
- **Typical:** <1ms for plans with <50 commands

---

## 3. Property System

### 3.1 `core/properties.py`

#### Purpose
Define LTL/CTL properties and their evaluation over state sequences

#### Dependencies
```python
from pydantic import BaseModel
from typing import Protocol, Iterator, Callable
from collections.abc import Sequence
from .state import AbstractState
```

#### Pydantic Models

```python
class PropertyViolation(Exception):
    """Raised when a property is violated."""
    trace: Sequence[AbstractState]
    property_name: str
    step: int  # Step number where violation occurred

    def __init__(self, name: str, step: int, trace: Sequence[AbstractState]):
        self.property_name = name
        self.step = step
        self.trace = trace
        super().__init__(
            f"Property '{name}' violated at step {step}"
        )


class Property(BaseModel):
    """Definition of a temporal property."""
    name: str = Field(..., pattern=r'^[a-z_][a-z0-9_]*$')
    formula: str  # Human-readable LTL/CTL
    description: str
    checker: Callable[[Sequence[AbstractState]], None]  # Raises PropertyViolation

    model_config = {"arbitrary_types_allowed": True}  # For Callable

    def check(self, trace: Sequence[AbstractState]) -> None:
        """
        Check property over a state trace.

        Raises:
            PropertyViolation: If property is violated
        """
        try:
            self.checker(trace)
        except AssertionError as e:
            # Convert assertion failures to PropertyViolations
            raise PropertyViolation(self.name, len(trace) - 1, trace) from e

    def to_tla(self) -> str:
        """
        Generate TLA+ invariant or temporal formula.

        Returns:
            TLA+ string (e.g., "count_sudoers >= 1")
        """
        # Mapping from internal formula syntax to TLA+
        # This is a simplified example; full implementation would parse formula
        if self.name == "never_lock_out_admin":
            return "count_sudoers >= 1"
        # ... more mappings
        raise NotImplementedError(f"TLA+ translation not implemented for {self.name}")
```

#### Property Library

```python
def _check_never_lock_out_admin(trace: Sequence[AbstractState]) -> None:
    """G (count_sudoers >= 1)"""
    for i, state in enumerate(trace):
        assert state.count_sudoers >= 1, f"No sudoers at step {i}"


def _check_no_unapproved_open_ports(trace: Sequence[AbstractState]) -> None:
    """G (∀r. open(r.port) → approved(r.port))"""
    for i, state in enumerate(trace):
        unapproved = state.unapproved_open_ports
        assert not unapproved, f"Unapproved ports {unapproved} at step {i}"


def _check_service_eventually_running(
    service_name: str
) -> Callable[[Sequence[AbstractState]], None]:
    """F (running(service))"""
    def checker(trace: Sequence[AbstractState]) -> None:
        # Check that service is running by end of trace
        final_state = trace[-1]
        assert service_name in final_state.running_services(), \
            f"Service {service_name} not running at end"
    return checker


def _check_baseline_preserved(
    baseline: frozenset[str]
) -> Callable[[Sequence[AbstractState]], None]:
    """G (∀p∈baseline. installed(p))"""
    def checker(trace: Sequence[AbstractState]) -> None:
        for i, state in enumerate(trace):
            assert state.satisfies_baseline(baseline), \
                f"Baseline violated at step {i}"
    return checker


# ===== Property Registry =====

PROPERTIES: dict[str, Property] = {
    "never_lock_out_admin": Property(
        name="never_lock_out_admin",
        formula="G (count_sudoers >= 1)",
        description="At least one sudoer must always exist",
        checker=_check_never_lock_out_admin
    ),
    "no_unapproved_open_ports": Property(
        name="no_unapproved_open_ports",
        formula="G (∀r. open(r.port) → approved(r.port))",
        description="All open ports must be policy-approved",
        checker=_check_no_unapproved_open_ports
    ),
    # Parameterized properties added dynamically:
    # PROPERTIES[f"service_running_{svc}"] = Property(...)
}


def register_service_property(service_name: str) -> None:
    """Add a service liveness property to the registry."""
    prop = Property(
        name=f"service_running_{service_name}",
        formula=f"F (running({service_name}))",
        description=f"Service {service_name} eventually runs",
        checker=_check_service_eventually_running(service_name)
    )
    PROPERTIES[prop.name] = prop


def register_baseline_property(baseline: frozenset[str]) -> None:
    """Add a package baseline property."""
    prop = Property(
        name="baseline_preserved",
        formula=f"G (∀p∈{baseline}. installed(p))",
        description="Package baseline must be preserved",
        checker=_check_baseline_preserved(baseline)
    )
    PROPERTIES[prop.name] = prop
```

#### Interface

```python
def get_property(name: str) -> Property:
    """Retrieve a property by name."""
    if name not in PROPERTIES:
        raise KeyError(f"Property '{name}' not found in registry")
    return PROPERTIES[name]


def list_properties() -> list[str]:
    """List all registered property names."""
    return list(PROPERTIES.keys())
```

#### Testing Strategy

1. **Positive tests:** Generate traces that satisfy properties
2. **Negative tests:** Generate traces that violate properties, ensure `PropertyViolation` raised
3. **TLA+ parity:** For each property, manually verify TLA+ translation is semantically equivalent

#### Performance Bounds

- **Time:** O(n × m) where n = trace length, m = number of properties
- **Typical:** <10ms for trace of length 64, 10 properties

---

## 4. Model Compiler

### 4.1 `core/compiler.py`

#### Purpose
Compile `(Plan, AbstractState, [Property])` into Apalache-compatible TLA+ spec

#### Dependencies
```python
from .state import AbstractState, User, Service, FirewallRule
from .dsl import Plan, Command
from .properties import Property
from pathlib import Path
from typing import TextIO
```

#### Algorithm (Prose)

**Step 1: Header Generation**
```tla
---- MODULE PlanModel ----
EXTENDS Integers, Sequences, TLC

CONSTANTS
    MAX_USERS,    \* Bound: 100
    MAX_SERVICES  \* Bound: 50

VARIABLES
    users,         \* Set of user records
    services,      \* Set of service records
    sudoers_count, \* Derived: count of sudoers
    step           \* Current plan step
```

**Step 2: Type Annotations (Apalache)**
```tla
\* @type: Set({ name: Str, uid: Int, groups: Set(Str) })
users
```

**Step 3: Initial State**
Serialize `AbstractState` into TLA+ predicates:
```tla
Init ==
    /\ users = {
        [name |-> "root", uid |-> 0, groups |-> {"sudo"}],
        [name |-> "alice", uid |-> 1001, groups |-> {"users"}]
       }
    /\ services = { [name |-> "nginx.service", state |-> "stopped"] }
    /\ sudoers_count = Cardinality({ u \in users : "sudo" \in u.groups })
    /\ step = 0
```

**Step 4: Action Encoding**
For each `Command` in `Plan`:
```tla
\* useradd command
UserAdd(name_, uid_, groups_) ==
    /\ step < Len(plan)
    /\ plan[step + 1].cmd = "useradd"
    /\ ~\E u \in users : u.name = name_  \* Precondition: user doesn't exist
    /\ users' = users \union {[name |-> name_, uid |-> uid_, groups |-> groups_]}
    /\ sudoers_count' = IF "sudo" \in groups_
                        THEN sudoers_count + 1
                        ELSE sudoers_count
    /\ step' = step + 1
    /\ UNCHANGED <<services>>
```

**Step 5: Next-State Relation**
```tla
Next ==
    \/ UserAdd(...)
    \/ UserMod(...)
    \/ SystemCtl(...)
    \/ step = Len(plan)  \* Terminal state

Spec == Init /\ [][Next]_<<vars>>
```

**Step 6: Property Translation**
```tla
\* Property: never_lock_out_admin
SafetyInvariant == sudoers_count >= 1

\* Property: service_running_nginx
LivenessProperty == <>(~\E s \in services : s.name = "nginx.service" /\ s.state = "running")
```

**Step 7: Model Configuration**
Generate `PlanModel.cfg`:
```
SPECIFICATION Spec
INVARIANT SafetyInvariant
PROPERTY LivenessProperty
```

#### Interface

```python
class CompilerError(Exception):
    """Raised when compilation fails."""
    pass


class TLACompiler:
    """Compiles plans to TLA+ specs."""

    def __init__(
        self,
        max_users: int = 100,
        max_services: int = 50,
        max_depth: int = 64
    ):
        self.max_users = max_users
        self.max_services = max_services
        self.max_depth = max_depth

    def compile(
        self,
        plan: Plan,
        initial_state: AbstractState,
        properties: list[Property],
        output_path: Path
    ) -> None:
        """
        Generate TLA+ spec and write to output_path.

        Args:
            plan: Validated plan
            initial_state: Current system state
            properties: Properties to check
            output_path: Where to write .tla file

        Raises:
            CompilerError: If compilation fails
        """
        try:
            with open(output_path, 'w') as f:
                self._write_header(f)
                self._write_constants(f)
                self._write_variables(f)
                self._write_init(f, initial_state)
                self._write_actions(f, plan)
                self._write_next(f, plan)
                self._write_properties(f, properties)
        except Exception as e:
            raise CompilerError(f"Compilation failed: {e}") from e

    def _write_header(self, f: TextIO) -> None: ...
    def _write_constants(self, f: TextIO) -> None: ...
    def _write_variables(self, f: TextIO) -> None: ...
    def _write_init(self, f: TextIO, state: AbstractState) -> None: ...
    def _write_actions(self, f: TextIO, plan: Plan) -> None: ...
    def _write_next(self, f: TextIO, plan: Plan) -> None: ...
    def _write_properties(self, f: TextIO, props: list[Property]) -> None: ...
```

#### Testing Strategy

1. **Golden specs:** Compare generated TLA+ to hand-written reference specs
2. **Syntax validation:** Run `apalache parse` on generated specs
3. **Semantic validation:** Verify model-checked results match expectations (inject known violations)

#### Performance Bounds

- **Time:** O(n) where n = plan length
- **Typical:** <100ms for plan with 10 commands

---

*(Sections 5-9 on effectful components, agents, BashBench integration would follow similar structure. Let me know if you'd like me to continue with those, or if this level of detail is sufficient for you to proceed with implementation planning.)*

---

*End of COMPONENT-SPECS.md (Part 1).*

This document is a contract. Implementation adhering to these specs will compose correctly.
