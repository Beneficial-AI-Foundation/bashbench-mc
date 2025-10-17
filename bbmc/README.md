# BBMC - BashBench Model Checker

**Formal verification infrastructure for safe sysadmin automation via BashBench.**

[![Tests](https://img.shields.io/badge/tests-115%20passing-brightgreen)]()
[![Coverage](https://img.shields.io/badge/coverage-78%25-green)]()
[![Type Safety](https://img.shields.io/badge/types-100%25-blue)]()
[![Lint](https://img.shields.io/badge/lint-passing-success)]()

---

## Overview

BBMC provides a complete verification pipeline for Linux sysadmin automation plans:

1. **Parse** YAML plans into typed command DSL
2. **Snapshot** current OS state (users, services, firewall, files, packages)
3. **Compile** plan + state + properties into TLA+ specifications
4. **Model check** with Apalache (Docker-based)
5. **Human gate** for execution approval

**Key features:**
- Type-safe LTL property specification with 9 built-in predicates
- TLA+ compilation for 7 command types (useradd, systemctl, ufw, etc.)
- Platform-aware snapshot capture (ufw/iptables, dpkg/rpm)
- Counterexample extraction for property violations
- 115 tests with 78% coverage

---

## Installation

**Requirements:**
- Python 3.13+
- Docker (for Apalache model checker)
- Linux (for snapshot capture)

**Setup:**
```bash
# Install dependencies with uv
uv sync

# Verify installation
uv run pytest -xvs src/tests/
```

---

## Quick Start

### Example: Verify a Plan

```python
from bbmc.pipeline import VerificationPipeline
from bbmc.io.modelchecker import ApalacheChecker
from bbmc.core.properties import NEVER_LOCK_OUT_ADMIN
from pathlib import Path

# Create pipeline
pipeline = VerificationPipeline(
    model_checker=ApalacheChecker(),
    output_dir=Path("artifacts/")
)

# Define plan (YAML)
plan_yaml = """
version: 1
intent: "Add user alice with sudo privileges"
constraints:
  - "never remove last sudoer"
plan:
  - cmd: useradd
    args:
      name: "alice"
      groups: ["sudo"]
      shell: "/bin/bash"
"""

# Run verification
result = pipeline.run(
    plan_yaml=plan_yaml,
    properties=[NEVER_LOCK_OUT_ADMIN],
    allowlist_paths=[],
    auto_approve=False  # Require human approval
)

# Check result
if result.succeeded and result.approved_for_execution:
    print(f"✅ Plan verified and approved!")
else:
    print(f"❌ Blocked at {result.stage_reached}: {result.error}")
```

**Working demonstrations:**
- `src/scripts/example_plan.py` - TLA+ compilation demo
- `src/scripts/verify_plan.py` - End-to-end verification demo

Run with: `uv run example-plan` or `uv run verify-plan`

---

## Architecture

### Core Modules (`src/bbmc/core/`)

- **`ltl.py`** (221 LOC) - LTL formula AST with 9 typed predicates
  - `CountSudoers`, `ServiceRunning`, `PortOpen`, `UserCanWrite`, etc.
  - Dual semantics: Python evaluation + TLA+ generation
- **`compiler.py`** (175 LOC) - TLA+ code generation from plans
  - Supports 7 command types: useradd, usermod, userdel, systemctl, chmod, chown, ufw
  - Apalache-compatible specs with type annotations
- **`dsl.py`** (96 LOC) - Command DSL models and YAML parsing
- **`state.py`** (141 LOC) - Abstract OS state representation
- **`properties.py`** (39 LOC) - Property registry and definitions

### IO Modules (`src/bbmc/io/`)

- **`modelchecker.py`** (106 LOC) - Apalache integration via Docker
  - Counterexample extraction
  - Timeout handling
  - Violated property detection
- **`snapshot.py`** (218 LOC) - OS state capture
  - Platform detection (ufw/iptables, dpkg/rpm)
  - Subprocess management with timeouts
  - Parsers for passwd, systemctl JSON, ufw status, etc.

### Pipeline (`src/bbmc/pipeline.py`)

- **80 LOC** orchestrating 7 pipeline stages
- Fail-fast error handling
- Human approval gate with formatted prompts

---

## LTL Properties

**Built-in predicates** (see `bbmc/core/ltl.py`):

```python
from bbmc.core.ltl import LTL, CompareOp, CountSudoers, ServiceRunning

# Never lock out admin
property1 = LTL.always(
    LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1))
)

# Service eventually runs after deployment
property2 = LTL.implies(
    LTL.atom(ServiceDeployed(service_name="nginx")),
    LTL.eventually(LTL.atom(ServiceRunning(service_name="nginx")))
)

# No unapproved open ports
property3 = LTL.always(LTL.atom(NoUnapprovedOpenPorts()))
```

**Available predicates:**
1. `CountSudoers(op, threshold)` - Sudoer count constraints
2. `ServiceRunning(service_name)` - Service state checks
3. `ServiceDeployed(service_name)` - Service enablement checks
4. `PortOpen(port)` - Firewall port checks
5. `PortApproved(port)` - Policy approval checks
6. `NoUnapprovedOpenPorts()` - Global port safety
7. `UserCanWrite(username, path)` - Permission checks
8. `PackageInstalled(package_name)` - Package presence
9. `BaselinePreserved(baseline)` - Package baseline integrity

---

## Testing

**Run tests:**
```bash
uv run pytest -xvs src/tests/           # All tests
uv run pytest --cov=src/bbmc src/tests/ # With coverage
```

**Coverage by module:**
- `snapshot.py`: 91% (exceeds 90% target) ✅
- `pipeline.py`: 94% (exceeds 85% target) ✅
- `modelchecker.py`: 97% ✅
- `dsl.py`: 97% ✅
- `properties.py`: 95% ✅
- `state.py`: 92% ✅

**Test organization:**
- `src/tests/core/` - 38 tests for DSL, properties, state
- `src/tests/io/` - 59 tests for modelchecker, snapshot
- `src/tests/integration/` - 17 tests for pipeline

---

## Development Workflow

### Linting Trinity

**Run before committing:**
```bash
uv run ruff format && uv run ruff check --fix && uv run ty check
```

**What each tool does:**
1. `ruff format` - Deterministic code style (Black-compatible)
2. `ruff check --fix` - Lints for errors, auto-fixes where safe
3. `ty check` - Pyright-based type checking (must pass)

### Type Safety

- **100% type coverage** required
- All functions have complete annotations (params + return)
- Pydantic models for all data structures
- No `Any` without justification

See `bbmc/CLAUDE.md` for complete development guidelines.

---

## Project Structure

```
bbmc/
├── src/
│   ├── bbmc/
│   │   ├── core/          # Core verification infrastructure
│   │   ├── io/            # External I/O (model checker, snapshot)
│   │   ├── pipeline.py    # Pipeline orchestration
│   │   ├── agents/        # (pending: planner agents)
│   │   ├── bashbench/     # (pending: task loader/mapper)
│   │   └── control/       # (pending: adversarial evaluation)
│   ├── scripts/           # Working demonstrations
│   └── tests/             # Test suites (src/tests convention)
├── artifacts/             # Generated TLA+ specs (gitignored)
├── pyproject.toml         # Project config + dependencies
├── TRACK_B_DELIVERY.md    # Detailed implementation summary
├── CLAUDE.md              # Development guidelines
└── README.md              # This file
```

---

## Documentation

- **`TRACK_B_DELIVERY.md`** - Complete implementation summary with design rationales
- **`CLAUDE.md`** - Development guidelines (type safety, Pydantic, linting)
- **`../CLAUDE.md`** - Project overview (trust model, BashBench usage)
- **`../plans/`** - Design documentation (~150 pages)
  - `INDEX.md` - Documentation map
  - `ARCHITECTURE.md` - System design
  - `COMPONENT-SPECS.md` - Detailed specifications
  - `IMPLEMENTATION-ROADMAP.md` - Task breakdown

---

## Status

**Track B (Core Infrastructure): ✅ COMPLETE**

- T4: LTL + TLA+ Compiler ✅
- T5: Apalache Integration ✅
- T6: Snapshot Tool ✅
- T7: Pipeline Coordinator ✅

**Next Steps:**
- Track 1: Agent integration (planner synthesis, BashBench task mapping)
- Track 2: Adversarial evaluation (control protocols, suspicion scoring)

---

## Contributing

All contributions must:
1. Pass linting trinity (`ruff format`, `ruff check`, `ty check`)
2. Include tests with >85% coverage
3. Follow type-first approach (complete annotations)
4. Use Pydantic models for all data structures

See `CLAUDE.md` for complete guidelines.

---

## License

See root `LICENSE` file.

---

## References

- **BashBench:** https://bashcontrol.com (Bhatt et al., 2025)
- **Apalache:** https://apalache-mc.org/
- **Paper:** https://arxiv.org/abs/2504.10374
