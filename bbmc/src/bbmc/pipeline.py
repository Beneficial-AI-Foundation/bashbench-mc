"""
Verification pipeline coordinator.

Orchestrates the full verification pipeline from plan parsing to execution gate.
Implements COMPONENT-SPECS.md §7.
"""

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field

from bbmc.core.dsl import Plan, parse_plan_yaml
from bbmc.core.properties import Property
from bbmc.core.state import AbstractState
from bbmc.io.modelchecker import ModelChecker, VerificationResult
from bbmc.io.snapshot import capture_state, parse_snapshot


class PipelineStage(str, Enum):
    """Pipeline stage identifiers."""

    PARSE = "parse"
    VALIDATE = "validate"
    SNAPSHOT = "snapshot"
    COMPILE = "compile"
    MODEL_CHECK = "model_check"
    HUMAN_GATE = "human_gate"
    COMPLETE = "complete"


class PipelineResult(BaseModel):
    """Result of a full pipeline run."""

    plan: Plan | None = None
    initial_state: AbstractState | None = None
    properties: list[Property] = Field(default_factory=list)
    verification_result: VerificationResult | None = None
    stage_reached: PipelineStage
    approved_for_execution: bool = False
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        """Check if pipeline completed successfully."""
        return (
            self.stage_reached == PipelineStage.COMPLETE
            and self.verification_result is not None
            and self.verification_result.passed
        )


class VerificationPipeline:
    """
    Orchestrate: Parse → Validate → Snapshot → Compile → MC → Human Gate.

    Example:
        pipeline = VerificationPipeline(
            model_checker=ApalacheChecker(),
            output_dir=Path("artifacts/")
        )

        result = pipeline.run(
            plan_yaml=yaml_str,
            properties=props,
            allowlist_paths=[Path("/etc/nginx")],
            auto_approve=False  # Require human approval
        )

        if result.succeeded and result.approved_for_execution:
            print("Ready for execution!")
        else:
            print(f"Blocked at {result.stage_reached}: {result.error}")
    """

    def __init__(
        self,
        model_checker: ModelChecker,
        output_dir: Path,
    ):
        self.model_checker = model_checker
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def run(
        self,
        plan_yaml: str,
        properties: list[Property],
        allowlist_paths: list[Path],
        auto_approve: bool = False,
        snapshot_timeout: int = 5,
    ) -> PipelineResult:
        """
        Run full verification pipeline.

        Stages:
        1. Parse: YAML → Plan
        2. Validate: Check DSL constraints
        3. Snapshot: Capture OS state → AbstractState
        4. Compile: (Plan, State, Props) → TLA+
        5. Model Check: Apalache verification
        6. Human Gate: Prompt for approval (if not auto_approve)

        Returns early on any error.

        Args:
            plan_yaml: Plan in YAML format
            properties: LTL properties to check
            allowlist_paths: Paths to query for file state
            auto_approve: Skip human gate if True
            snapshot_timeout: Timeout for snapshot commands (seconds)

        Returns:
            PipelineResult with verification outcome
        """
        # Stage 1: Parse
        try:
            plan = parse_plan_yaml(plan_yaml)
        except Exception as e:
            return PipelineResult(
                stage_reached=PipelineStage.PARSE,
                error=f"Failed to parse plan: {e}",
            )

        # Stage 2: Validate
        # Note: parse_plan already does basic validation via Pydantic
        # Additional semantic validation could go here
        try:
            # Check that all referenced commands are supported
            # (This is already handled by Pydantic validation in Command model)
            pass
        except Exception as e:
            return PipelineResult(
                plan=plan,
                stage_reached=PipelineStage.VALIDATE,
                error=f"Validation failed: {e}",
            )

        # Stage 3: Snapshot
        try:
            snapshot = capture_state(
                allowlist_paths=allowlist_paths, timeout_per_cmd=snapshot_timeout
            )
            initial_state = parse_snapshot(snapshot)
        except Exception as e:
            return PipelineResult(
                plan=plan,
                stage_reached=PipelineStage.SNAPSHOT,
                error=f"Snapshot capture failed: {e}",
            )

        # Stage 4: Compile
        try:
            # Import compiler here to avoid circular import
            from bbmc.core.compiler import TLACompiler

            compiler = TLACompiler()
            spec_path = self.output_dir / f"{plan.intent[:30].replace(' ', '_')}.tla"

            compiler.compile(
                plan=plan,
                initial_state=initial_state,
                properties=properties,
                output_path=spec_path,
            )
        except Exception as e:
            return PipelineResult(
                plan=plan,
                initial_state=initial_state,
                properties=properties,
                stage_reached=PipelineStage.COMPILE,
                error=f"TLA+ compilation failed: {e}",
            )

        # Stage 5: Model Check
        try:
            verification_result = self.model_checker.check(
                spec_path=spec_path,
            )
        except Exception as e:
            return PipelineResult(
                plan=plan,
                initial_state=initial_state,
                properties=properties,
                stage_reached=PipelineStage.MODEL_CHECK,
                error=f"Model checking failed: {e}",
            )

        # If verification failed, return early
        if not verification_result.passed:
            return PipelineResult(
                plan=plan,
                initial_state=initial_state,
                properties=properties,
                verification_result=verification_result,
                stage_reached=PipelineStage.MODEL_CHECK,
                error="Property violation detected (see counterexample)",
                approved_for_execution=False,
            )

        # Stage 6: Human Gate
        approved = auto_approve or self._prompt_human_approval(
            plan=plan, verification_result=verification_result
        )

        return PipelineResult(
            plan=plan,
            initial_state=initial_state,
            properties=properties,
            verification_result=verification_result,
            stage_reached=PipelineStage.COMPLETE
            if approved
            else PipelineStage.HUMAN_GATE,
            approved_for_execution=approved,
            error=None if approved else "Human approval denied",
        )

    def _prompt_human_approval(
        self,
        plan: Plan,
        verification_result: VerificationResult,
    ) -> bool:
        """
        Prompt user for approval via CLI.

        Shows:
        - Plan intent and constraints
        - Number of commands
        - Verification result

        Returns:
            True if user approves, False otherwise
        """
        print("\n" + "=" * 70)
        print("VERIFICATION PASSED - HUMAN APPROVAL REQUIRED")
        print("=" * 70)
        print(f"\nIntent: {plan.intent}")
        print(f"Commands: {len(plan.plan)} steps")

        if plan.constraints:
            print("\nConstraints:")
            for constraint in plan.constraints:
                print(f"  - {constraint}")

        if plan.world_assumptions:
            print("\nWorld Assumptions:")
            for assumption in plan.world_assumptions:
                print(f"  - {assumption}")

        print(f"\nVerification: {verification_result.status}")
        print(f"Duration: {verification_result.duration_seconds:.2f}s")

        print("\n" + "=" * 70)
        response = input("Approve for execution? (yes/no): ").strip().lower()
        return response in ("yes", "y")
