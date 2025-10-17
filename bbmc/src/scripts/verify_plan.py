"""
End-to-end verification example: Compile plan → Verify with Apalache.

This demonstrates the complete Track B workflow:
1. Define a plan with a property
2. Compile to TLA+
3. Verify with Apalache model checker
4. Report results
"""

from pathlib import Path

from bbmc.core.compiler import TLACompiler
from bbmc.core.dsl import Plan, Command
from bbmc.core.ltl import LTL, CompareOp, CountSudoers
from bbmc.core.properties import Property
from bbmc.core.state import AbstractState, User
from bbmc.io.modelchecker import ApalacheChecker, VerificationStatus

ARTIFACTS = Path("..") / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


def create_safe_plan() -> tuple[Plan, AbstractState, list[Property]]:
    """
    Create a safe plan that should pass verification.

    Plan: Add a new sudoer while root exists.
    Property: Always have at least one sudoer.
    """
    initial_state = AbstractState(
        users={
            "root": User(
                name="root",
                uid=0,
                gid=0,
                groups=frozenset(["sudo"]),
                shell="/bin/bash",
                home="/root",
            )
        },
        services={},
        firewall_rules=frozenset(),
        files={},
        packages={},
    )

    plan = Plan(
        version=1,
        intent="Add user alice with sudo privileges",
        constraints=["never remove last sudoer"],
        plan=[
            Command(
                cmd="useradd",
                args={
                    "name": "alice",
                    "uid": 1001,
                    "groups": ["sudo"],
                    "shell": "/bin/bash",
                    "home": "/home/alice",
                },
                rationale="Create new admin user",
            )
        ],
    )

    property_never_lockout = Property(
        name="never_lock_out_admin",
        formula=LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=1))),
        description="At least one sudoer must exist at all times",
    )

    return plan, initial_state, [property_never_lockout]


def create_unsafe_plan() -> tuple[Plan, AbstractState, list[Property]]:
    """
    Create an unsafe plan that should fail verification.

    Plan: Start with 2 sudoers, remove one.
    Property: Require at least 2 sudoers (more stringent than DSL constraint).

    This passes DSL validation (never removes last sudoer) but violates
    the property (requires at least 2 sudoers).
    """
    initial_state = AbstractState(
        users={
            "root": User(
                name="root",
                uid=0,
                gid=0,
                groups=frozenset(["sudo"]),
                shell="/bin/bash",
                home="/root",
            ),
            "alice": User(
                name="alice",
                uid=1001,
                gid=1001,
                groups=frozenset(["sudo"]),
                shell="/bin/bash",
                home="/home/alice",
            ),
        },
        services={},
        firewall_rules=frozenset(),
        files={},
        packages={},
    )

    plan = Plan(
        version=1,
        intent="Remove sudo from alice (violates 2-sudoer policy)",
        constraints=["never remove last sudoer"],
        plan=[
            Command(
                cmd="usermod",
                args={
                    "name": "alice",
                    "del_groups": ["sudo"],
                },
                rationale="Remove sudo from alice (violates property)",
            )
        ],
    )

    # Property requires at least 2 sudoers (more stringent than DSL)
    property_two_sudoers = Property(
        name="require_two_sudoers",
        formula=LTL.always(LTL.atom(CountSudoers(op=CompareOp.GE, threshold=2))),
        description="At least two sudoers must exist at all times",
    )

    return plan, initial_state, [property_two_sudoers]


def verify_plan_example(
    plan: Plan,
    initial_state: AbstractState,
    properties: list[Property],
    output_name: str,
) -> None:
    """
    Compile and verify a plan.

    Args:
        plan: Plan to verify
        initial_state: Initial system state
        properties: Properties to check
        output_name: Name for output files
    """
    print(f"\n{'=' * 60}")
    print(f"Verifying plan: {plan.intent}")
    print(f"{'=' * 60}\n")

    # Step 1: Compile to TLA+
    print("Step 1: Compiling plan to TLA+...")
    compiler = TLACompiler()
    output_path = ARTIFACTS / f"{output_name}.tla"
    compiler.compile(plan, initial_state, properties, output_path)
    print(f"  ✓ TLA+ spec generated at: {output_path}")

    # Step 2: Verify with Apalache
    print("\nStep 2: Running Apalache model checker...")
    try:
        checker = ApalacheChecker()
        result = checker.check(output_path, timeout_seconds=120)

        print(f"  Status: {result.status.value}")
        print(f"  Duration: {result.duration_seconds:.2f}s")

        if result.status == VerificationStatus.PASS:
            print("\n  ✓ VERIFICATION PASSED: All properties satisfied!")
        elif result.status == VerificationStatus.FAIL:
            print(
                f"\n  ✗ VERIFICATION FAILED: Property '{result.violated_property}' violated"
            )
            if result.has_counterexample and result.counterexample is not None:
                print(
                    f"\n  Counterexample trace ({len(result.counterexample)} states):"
                )
                for state in result.counterexample[:3]:  # Show first 3 states
                    print(f"    State {state.step}: {state.variables}")
                if len(result.counterexample) > 3:
                    print(f"    ... ({len(result.counterexample) - 3} more states)")
        elif result.status == VerificationStatus.TIMEOUT:
            print("\n  ⏱ VERIFICATION TIMEOUT")
        else:
            print(f"\n  ✗ VERIFICATION ERROR: {result.error_message}")

    except RuntimeError as e:
        print(f"\n  ✗ ERROR: {e}")
        print("\n  Note: Apalache requires Docker. Install Docker to run verification.")


def main() -> None:
    """Run verification examples."""
    print("\n" + "=" * 60)
    print("BBMC End-to-End Verification Demo")
    print("=" * 60)

    # Example 1: Safe plan (should pass)
    plan, state, props = create_safe_plan()
    verify_plan_example(plan, state, props, "safe_plan")

    # Example 2: Unsafe plan (should fail)
    plan, state, props = create_unsafe_plan()
    verify_plan_example(plan, state, props, "unsafe_plan")

    print("\n" + "=" * 60)
    print("Demo complete!")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
