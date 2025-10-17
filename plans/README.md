# BBMC Design Documentation

This directory contains the complete architectural and implementation design for the **BashBench Model Checker (BBMC)** prototype.

---

## Start Here

👉 **[INDEX.md](INDEX.md)** — Complete documentation map with reading order recommendations

---

## Quick Links by Persona

### 🎯 **I want to understand the project** (10 minutes)
→ Read: [DESIGN-SUMMARY.md](DESIGN-SUMMARY.md)

### 🏗️ **I'm implementing a component** (need detailed specs)
→ Read: [COMPONENT-SPECS.md](COMPONENT-SPECS.md)

### 🔬 **I'm testing or evaluating** (need metrics and tests)
→ Read: [TESTING-AND-EVALUATION.md](TESTING-AND-EVALUATION.md)

### 📋 **I'm planning a sprint** (need task breakdown)
→ Read: [IMPLEMENTATION-ROADMAP.md](IMPLEMENTATION-ROADMAP.md)

### 🔧 **I'm integrating components** (need data flow)
→ Read: [VERIFICATION-PIPELINE.md](VERIFICATION-PIPELINE.md)

### 🧠 **I want to understand the design philosophy** (the "why")
→ Read: [ARCHITECTURE.md](ARCHITECTURE.md)

---

## Document List

| Document | Purpose | Audience | Length |
|----------|---------|----------|--------|
| **[INDEX.md](INDEX.md)** | Documentation map | All | 5 pages |
| **[DESIGN-SUMMARY.md](DESIGN-SUMMARY.md)** | Executive overview | New contributors, reviewers | 15 pages |
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | System design | Implementors, architects | 30 pages |
| **[COMPONENT-SPECS.md](COMPONENT-SPECS.md)** | Module specifications | Developers | 25 pages (partial) |
| **[VERIFICATION-PIPELINE.md](VERIFICATION-PIPELINE.md)** | End-to-end pipeline | Integrators, CI engineers | 25 pages |
| **[TESTING-AND-EVALUATION.md](TESTING-AND-EVALUATION.md)** | Testing strategy | QA, researchers | 30 pages |
| **[IMPLEMENTATION-ROADMAP.md](IMPLEMENTATION-ROADMAP.md)** | Task breakdown | Project managers | 20 pages |

**Total:** ~150 pages of design documentation

---

## Design Principles

These documents embody a **paranoid design philosophy**:

1. **Verify before execute** — No unsafe mutations without proof
2. **Types as theorems** — Every type hint is a contract
3. **Pure/effectful separation** — Clear boundaries prevent side effects
4. **Defense in depth** — Multiple independent safety layers
5. **Measure everything** — Observability at every stage
6. **Fail explicitly** — No silent failures, clear error modes

---

## Contributing to Documentation

**When implementing:** Update relevant sections in `COMPONENT-SPECS.md` as you discover edge cases.

**When fixing bugs:** Document root cause analysis in commit messages, add to "Error Modes" sections.

**When adding features:** Update `ARCHITECTURE.md` (if design changes) and `IMPLEMENTATION-ROADMAP.md` (new tasks).

**When performance changes:** Update benchmarks in `TESTING-AND-EVALUATION.md`.

---

## External Resources

- **Project root docs:** `../CLAUDE.md`, `../BASHBENCH-USAGE.md`, `../bbmc/CLAUDE.md`
- **BashBench data:** `../data/bashbench.json`
- **Apalache:** https://apalache-mc.org
- **Pydantic AI:** https://ai.pydantic.dev

---

**Questions?** Open an issue or ask in project discussions.

*This documentation is living—it evolves with the code. Keep it synchronized.*
