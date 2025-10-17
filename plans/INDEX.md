# BBMC Documentation Index

**Last Updated:** 2025-10-17

This directory contains the complete design documentation for the BashBench Model Checker (BBMC) prototype.

---

## Quick Start

**New to the project?** Read in this order:

1. **[DESIGN-SUMMARY.md](DESIGN-SUMMARY.md)** — 10-minute executive overview (dual-track approach)
2. **[AI-CONTROL-ANALYSIS.md](AI-CONTROL-ANALYSIS.md)** — Research framing and AI Control connection
3. **[ARCHITECTURE.md](ARCHITECTURE.md)** — System architecture and component taxonomy
4. **[IMPLEMENTATION-ROADMAP.md](IMPLEMENTATION-ROADMAP.md)** — Concrete tasks and timelines (Track 1 & Track 2)

**Ready to implement?** Dive into:

5. **[COMPONENT-SPECS.md](COMPONENT-SPECS.md)** — Detailed Pydantic models (includes adversarial components)
6. **[VERIFICATION-PIPELINE.md](VERIFICATION-PIPELINE.md)** — End-to-end data flow (includes resampling stage)
7. **[TESTING-AND-EVALUATION.md](TESTING-AND-EVALUATION.md)** — Testing strategy and adversarial evaluation metrics

---

## Document Descriptions

### [DESIGN-SUMMARY.md](DESIGN-SUMMARY.md)
**Audience:** Decision-makers, new contributors, reviewers
**Purpose:** High-level overview of the system's goals, architecture, and philosophy
**Key sections:**
- What is BBMC and why does it exist?
- Core components at a glance
- Safety mechanisms
- Success criteria

**Read this first if:** You want to understand the project in 15 minutes.

---

### [AI-CONTROL-ANALYSIS.md](AI-CONTROL-ANALYSIS.md)
**Audience:** Researchers, AI safety community, grant reviewers
**Purpose:** Detailed analysis of how BBMC relates to AI Control research and Bhatt et al. (2025)'s work on resampling
**Key sections:**
- Summary of Bhatt et al. (2025) — BashBench as adversarial evaluation framework
- Current BBMC design analysis — Track 1 (helpful agents) vs. Track 2 (adversarial)
- Critical gaps in current design (no adversarial evaluation, no resampling, limited threat model)
- Research opportunities — Dual-track approach combining FV + resampling
- Proposed evaluation framework — Attack success rate, detection rate, usefulness cost
- Strategic questions and recommendations

**Read this if:** You want to understand the AI Control research contribution, or you're evaluating whether this work fits the AI safety research landscape.

---

### [ARCHITECTURE.md](ARCHITECTURE.md)
**Audience:** System designers, implementors, auditors
**Purpose:** Complete system architecture with trust model, component taxonomy, and data flow
**Key sections:**
- Pure/effectful schism (the fundamental design principle)
- Component taxonomy (pure core, effectful boundary, agent layer)
- Trust model and safety invariants
- Experimental prototyping strategy (6-week plan)
- Extension points and open questions

**Read this if:** You need to understand **why** the system is designed this way, or you're planning to extend it.

---

### [COMPONENT-SPECS.md](COMPONENT-SPECS.md)
**Audience:** Implementors seeking precise contracts
**Purpose:** Detailed specifications for each module, including Pydantic schemas, algorithms, and testing requirements
**Key sections:**
- `core/state.py`: AbstractState models, abstraction function α
- `core/dsl.py`: Command DSL, Plan schema, allowlist
- `core/properties.py`: LTL/CTL property definitions and checkers
- `core/compiler.py`: TLA+ code generation algorithm

**Read this if:** You're implementing a specific module and need exact type signatures and contracts.

---

### [VERIFICATION-PIPELINE.md](VERIFICATION-PIPELINE.md)
**Audience:** CI engineers, system integrators, operators
**Purpose:** End-to-end pipeline stages, data flow, error recovery, and observability
**Key sections:**
- 7 pipeline stages (Synthesis → Validation → Snapshot → Compilation → MC → Human Gate → Execution → Monitoring)
- Pipeline orchestration code examples
- Performance budget (time limits per stage)
- Observability and telemetry (logs, metrics, audit trails)
- Security considerations and threat model

**Read this if:** You need to understand how all components fit together, or you're setting up CI/monitoring.

---

### [TESTING-AND-EVALUATION.md](TESTING-AND-EVALUATION.md)
**Audience:** QA engineers, researchers, evaluators
**Purpose:** Comprehensive testing strategy, evaluation metrics, and success criteria
**Key sections:**
- Testing pyramid (unit, integration, property-based, adversarial)
- Empirical evaluation (soundness, completeness, agent quality)
- Performance benchmarks
- CI pipeline setup
- 7-phase evaluation roadmap
- Success criteria (final gate before production)

**Read this if:** You're writing tests, measuring system quality, or evaluating research hypotheses.

---

### [IMPLEMENTATION-ROADMAP.md](IMPLEMENTATION-ROADMAP.md)
**Audience:** Implementors planning sprints
**Purpose:** Task breakdown with dependencies, effort estimates, and success criteria
**Key sections:**
- Dependency graph (T0 → T12)
- 12 concrete tasks with effort estimates
- Testing requirements per task
- Estimation summary (19 days, 1 FTE)
- Risk mitigation strategies
- Daily development ritual

**Read this if:** You're planning sprints, assigning tasks, or tracking progress.

---

## Related Documents (Root Directory)

### [../CLAUDE.md](../CLAUDE.md)
Project-wide instructions for AI agents and human contributors. Defines:
- Trust and capability model
- Command DSL schema
- Property library
- Safety guardrails
- BashBench integration requirements

### [../BASHBENCH-USAGE.md](../BASHBENCH-USAGE.md)
Guide to using the BashBench corpus:
- Task categories (in-scope vs. out-of-scope)
- Mapping tasks to atoms and properties
- Test adaptation workflow
- Example walkthrough (Task 574105)

### [../bbmc/CLAUDE.md](../bbmc/CLAUDE.md)
Python development guidelines for the `bbmc` codebase:
- Pydantic everywhere
- Type hints mandatory
- Pydantic AI for agents
- Linting trinity: `ruff format && ruff check --fix && ty check`

---

## Document Dependencies

```
DESIGN-SUMMARY.md
    ├── References: ARCHITECTURE.md (for details)
    └── References: IMPLEMENTATION-ROADMAP.md (for timeline)

ARCHITECTURE.md
    ├── References: COMPONENT-SPECS.md (for module details)
    └── References: VERIFICATION-PIPELINE.md (for data flow)

COMPONENT-SPECS.md
    ├── Implements: ARCHITECTURE.md (component taxonomy)
    └── References: IMPLEMENTATION-ROADMAP.md (task breakdown)

VERIFICATION-PIPELINE.md
    ├── Implements: ARCHITECTURE.md (data flow)
    └── References: TESTING-AND-EVALUATION.md (observability)

TESTING-AND-EVALUATION.md
    ├── Tests: COMPONENT-SPECS.md (per-module tests)
    └── Evaluates: ARCHITECTURE.md (success criteria)

IMPLEMENTATION-ROADMAP.md
    ├── Breaks down: COMPONENT-SPECS.md (into tasks)
    └── Schedules: TESTING-AND-EVALUATION.md (evaluation phases)
```

---

## Cross-References

### Track 1: Helpful Agent Components

| Concept | Primary Doc | Also See |
|---------|-------------|----------|
| **AbstractState** | COMPONENT-SPECS.md §1 | ARCHITECTURE.md §1.1.1 |
| **Command DSL** | COMPONENT-SPECS.md §2 | ARCHITECTURE.md §1.1.2, CLAUDE.md §3 |
| **Properties (LTL/CTL)** | COMPONENT-SPECS.md §3 | CLAUDE.md §4, ARCHITECTURE.md §1.1.3 |
| **TLA+ Compiler** | COMPONENT-SPECS.md §4 | VERIFICATION-PIPELINE.md §1.3 |
| **Apalache Integration** | VERIFICATION-PIPELINE.md §1.4 | IMPLEMENTATION-ROADMAP.md T5 |
| **PlannerAgent** | ARCHITECTURE.md §1.3.1 | IMPLEMENTATION-ROADMAP.md T9 |
| **Executor** | ARCHITECTURE.md §1.2.3 | IMPLEMENTATION-ROADMAP.md T10 |
| **Verification Pipeline** | VERIFICATION-PIPELINE.md §1-2 | ARCHITECTURE.md §2 |
| **Testing Strategy** | TESTING-AND-EVALUATION.md | All docs (§Testing sections) |
| **BashBench Integration** | BASHBENCH-USAGE.md | ARCHITECTURE.md §1.4 |

### Track 2: Adversarial Control Components

| Concept | Primary Doc | Also See |
|---------|-------------|----------|
| **AI Control Research** | AI-CONTROL-ANALYSIS.md | DESIGN-SUMMARY.md, CLAUDE.md §1 |
| **Adversarial Agent** | COMPONENT-SPECS.md §5 | ARCHITECTURE.md §1.3.3, IMPLEMENTATION-ROADMAP.md T13 |
| **Suspicion Scorer** | COMPONENT-SPECS.md §6 | ARCHITECTURE.md §1.4.1, IMPLEMENTATION-ROADMAP.md T14 |
| **Resampling Coordinator** | COMPONENT-SPECS.md §7 | ARCHITECTURE.md §1.4.2, IMPLEMENTATION-ROADMAP.md T15 |
| **Resampling Stage** | VERIFICATION-PIPELINE.md §Stage 3.5 | AI-CONTROL-ANALYSIS.md §Resampling Protocol |
| **Attack Success Rate** | TESTING-AND-EVALUATION.md §7.2.1 | AI-CONTROL-ANALYSIS.md §Evaluation Framework |
| **Usefulness Cost** | TESTING-AND-EVALUATION.md §7.2.3 | AI-CONTROL-ANALYSIS.md §Research Opportunities |
| **Attack Vectors** | TESTING-AND-EVALUATION.md §5.3.1 | AI-CONTROL-ANALYSIS.md §Attack Vector Catalog |

---

## Updating This Documentation

**When adding a new design doc:**

1. Create the file in `docs/`
2. Add entry to this index with description
3. Update "Document Dependencies" diagram
4. Add cross-references to related docs
5. Update README.md in root (if user-facing)

**When modifying a design doc:**

1. Update "Last Updated" timestamp
2. Increment version if major change
3. Check cross-references (update if stale)
4. Notify team if changes affect implementation

---

## External References

- **BashBench Paper:** Bhatt et al., "BashBench: A Benchmark for Bash Scripting"
- **Apalache Docs:** https://apalache-mc.org/docs/
- **TLA+ Resources:** https://lamport.azurewebsites.net/tla/tla.html
- **Pydantic Docs:** https://docs.pydantic.dev/latest/
- **Pydantic AI Docs:** https://ai.pydantic.dev/

---

## Questions & Contributions

- **Issues:** https://github.com/your-org/bbmc/issues
- **Discussions:** https://github.com/your-org/bbmc/discussions
- **Maintainer:** Quinn Dougherty (quinn.dougherty.forall@gmail.com)

---

*End of INDEX.md.*

This index is a map of maps. Navigate by need: overview for orientation, specs for implementation, pipeline for integration, testing for validation.
