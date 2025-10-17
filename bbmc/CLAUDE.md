# bbmc – Python Development Guidelines

**Audience:** AI agents and human contributors working on the `bbmc` (BashBench Model Checker) Python codebase.

**Purpose:** Establish conventions and workflows for maintaining type safety, structure, and verifiability in the model checking infrastructure.

---

## 1) Type Safety is Paramount

This codebase operates at the intersection of formal verification and runtime execution—a boundary where the slightest ambiguity can cascade into unsoundness or, worse, unsafe system mutations. To guard against this entropic drift:

### 1.1 Pydantic Everywhere

* **Use Pydantic models for all data structures** that cross boundaries:
  - Parsing external inputs (YAML plans, JSON state snapshots, BashBench task descriptors)
  - Serializing verification artifacts
  - Representing abstract OS state
  - Defining command DSL schemas

* **Why Pydantic?** Runtime validation, automatic serialization, JSON Schema generation, and a single source of truth for types. Every parse is a contract enforcement point.

* **Config via Pydantic Settings:** Use `pydantic-settings` for configuration management; never scatter env var parsing across modules.

### 1.2 Type Hints Are Mandatory

* **All function signatures** must have complete type annotations: parameters *and* return types.
* **No `Any` without justification.** If you must use `Any`, leave a comment explaining why the type cannot be narrowed.
* **Use `typing` constructs liberally:** `Protocol`, `TypedDict`, `Literal`, `TypeVar`, `Generic`, `Annotated`.
* **Prefer immutable types** where possible: `tuple` over `list`, `frozenset` over `set`, `Mapping` over `dict` in signatures.
* Notice we're in Python>=3.13, so you can use `type A = ...` and other aspects of the current era of python

---

## 2) Agent Development with Pydantic AI

* **Use `pydantic-ai` for all agent logic** that synthesizes plans, queries LLMs, or orchestrates verification loops.

* **Why Pydantic AI?** It provides:
  - Type-safe tool/function calling
  - Structured output parsing via Pydantic models
  - Built-in retry and validation
  - Clean separation between prompts, tools, and result schemas

* **Pattern:** Agent outputs → Pydantic model → validation → persistence/execution gating.

* **Example flow:**
  1. Agent produces a `PlanSchema` (Pydantic model)
  2. Schema validates command allow-lists, compensations, property references
  3. Model checker consumes validated plan
  4. Results are another Pydantic model: `VerificationResult`

---

## 3) Pre-commit Discipline: The Linting Trinity

Before you consider a change complete, **always** run:

```bash
uv run ruff format && uv run ruff check --fix && uv run ty check
```

**What each tool enforces:**

1. **`ruff format`**: Deterministic code style (Black-compatible). No debates, no drift.
2. **`ruff check --fix`**: Lints for common errors, unused imports, simplifiable code. Auto-fixes where safe.
3. **`ty check`**: Pyright-based static type checking. This is the final gate; if it fails, **fix the types**, do not silence with `# type: ignore` unless absolutely necessary (and document why).

**When to run:**

- After implementing any feature or fix
- Before committing
- When wrapping up a conversation with an AI agent

**CI will enforce this.** If these checks fail in CI, the PR is blocked. There is no appeals process; the types do not negotiate.

---

## 4) Project Structure Hygiene

* **Pure vs. Effectful:** Separate pure planning logic (deterministic, testable) from effectful runners (IO, subprocess calls).
  - Pure code: `bbmc/planner/`, `bbmc/models/`, `bbmc/verification/`
  - Effectful code: `bbmc/executor/`, `bbmc/monitor/`

* **Testing:**
  - Pure code → property-based tests (Hypothesis) + unit tests
  - Effectful code → integration tests with mocks/fixtures
  - Use `pytest` exclusively; leverage `pytest -xvs` for debugging

And remember: we like `src/tests` rather than `tests` as sibling to `src`.

* **Scripts & CLI Tools:**
  - All executable scripts go in `src/scripts/`
  - Each script must have a `main()` function as the entry point
  - Register scripts in `pyproject.toml` under `[project.scripts]`:
    ```toml
    [project.scripts]
    example-plan = "scripts.example_plan:main"
    verify-plan = "scripts.verify_plan:main"
    ```
  - Run scripts via `uv run <command>` (e.g., `uv run example-plan`)
  - **Never** call scripts directly with `python src/scripts/foo.py` in documentation or CI
  - Scripts should use `if __name__ == "__main__": main()` for backwards compatibility

* **No hidden state:** Avoid module-level mutable globals. Pass dependencies explicitly or use dependency injection (Pydantic AI supports this).

---

## 5) Documentation Expectations

* **Docstrings:** All public functions and classes must have docstrings. Use Google or NumPy style, whichever is consistent in the module.
* **Rationales over mechanics:** Explain *why* a design choice was made, not just *what* the code does.
* **Link to specs:** If a function implements a specific property or command semantics, reference the relevant section in `../CLAUDE.md` or `../BASHBENCH-USAGE.md`.

---

## 6) Error Handling

* **No silent failures.** Use `Result` types (e.g., `returns` library) or explicit exceptions.
* **Validate early:** Pydantic models should catch malformed inputs at the boundary; internal logic assumes validated data.
* **Fail fast:** If a precondition is violated (e.g., empty allow-list), raise immediately with a clear message.

---

## 7) Extending & Contributing

* When adding a **new command model**, provide:
  1. Pydantic schema for arguments
  2. Pre/post condition functions (pure)
  3. Unit tests + one integration test

* When adding a **new agent capability**, ensure:
  1. Tool definitions use Pydantic models for inputs/outputs
  2. Prompts reference schemas by name
  3. End-to-end test with mocked LLM responses

---

## 8) The Compact

This is infrastructure for *trustless automation*. Every type hint is a theorem, every Pydantic model a proof obligation, every `ty check` pass a certification. The code does not merely run; it testifies to its own correctness within the bounds we define.

When in doubt: **more types, fewer surprises.**

---

*End of bbmc/CLAUDE.md.*
