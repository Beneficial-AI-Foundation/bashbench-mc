"""
Model checker integration.

Provides a protocol for model checkers and an implementation for Apalache
via Docker per COMPONENT-SPECS.md §5.
"""

import re
import subprocess
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field


class VerificationStatus(str, Enum):
    """Status of verification run."""

    PASS = "PASS"
    FAIL = "FAIL"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"


class CounterexampleState(BaseModel):
    """A single state in a counterexample trace."""

    step: int
    variables: dict[str, Any]
    description: str = ""


class VerificationResult(BaseModel):
    """Result of a model checking run."""

    status: VerificationStatus
    duration_seconds: float
    counterexample: list[CounterexampleState] | None = None
    violated_property: str | None = None
    error_message: str | None = None
    stdout: str = ""
    stderr: str = ""
    timestamp: datetime = Field(default_factory=datetime.now)

    @property
    def passed(self) -> bool:
        """Check if verification passed."""
        return self.status == VerificationStatus.PASS

    @property
    def has_counterexample(self) -> bool:
        """Check if a counterexample was found."""
        return self.counterexample is not None and len(self.counterexample) > 0


class ModelChecker(Protocol):
    """Protocol for model checker implementations."""

    def check(
        self,
        spec_path: Path,
        timeout_seconds: int = 300,
    ) -> VerificationResult:
        """
        Run model checker on a TLA+ specification.

        Args:
            spec_path: Path to .tla file
            timeout_seconds: Maximum time to run (default: 5 minutes)

        Returns:
            VerificationResult with status and optional counterexample

        Raises:
            FileNotFoundError: If spec_path doesn't exist
            RuntimeError: If model checker isn't available
        """
        ...


class ApalacheChecker:
    """
    Apalache model checker via Docker.

    Uses ghcr.io/apalache-mc/apalache:latest by default.
    Assumes Docker is installed and accessible.
    """

    def __init__(
        self,
        docker_image: str = "ghcr.io/apalache-mc/apalache:latest",
        docker_timeout: int = 600,
    ):
        """
        Initialize Apalache checker.

        Args:
            docker_image: Docker image to use
            docker_timeout: Timeout for Docker operations (seconds)
        """
        self.docker_image = docker_image
        self.docker_timeout = docker_timeout
        self._verify_docker_available()

    def _verify_docker_available(self) -> None:
        """Check if Docker is available."""
        try:
            result = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if result.returncode != 0:
                raise RuntimeError("Docker is not available or not working")
        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            raise RuntimeError(f"Docker is not available: {e}") from e

    def check(
        self,
        spec_path: Path,
        timeout_seconds: int = 300,
    ) -> VerificationResult:
        """
        Run Apalache on a TLA+ specification.

        Args:
            spec_path: Path to .tla file
            timeout_seconds: Maximum time for verification

        Returns:
            VerificationResult

        Raises:
            FileNotFoundError: If spec_path doesn't exist
            RuntimeError: If Docker fails unexpectedly
        """
        if not spec_path.exists():
            raise FileNotFoundError(f"Spec file not found: {spec_path}")

        # Resolve to absolute path for Docker mount
        spec_path = spec_path.resolve()
        spec_dir = spec_path.parent
        spec_name = spec_path.name

        # Build Docker command
        # Mount the spec directory as /var/apalache (Apalache's working dir)
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{spec_dir}:/var/apalache",
            self.docker_image,
            "check",
            "--length=64",  # Bounded model checking depth
            spec_name,
        ]

        start_time = datetime.now()
        try:
            result = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=min(timeout_seconds, self.docker_timeout),
                check=False,
            )
            duration = (datetime.now() - start_time).total_seconds()

            return self._parse_result(
                result.returncode,
                result.stdout,
                result.stderr,
                duration,
            )

        except subprocess.TimeoutExpired:
            duration = (datetime.now() - start_time).total_seconds()
            return VerificationResult(
                status=VerificationStatus.TIMEOUT,
                duration_seconds=duration,
                error_message=f"Verification timed out after {timeout_seconds}s",
            )
        except Exception as e:
            duration = (datetime.now() - start_time).total_seconds()
            return VerificationResult(
                status=VerificationStatus.ERROR,
                duration_seconds=duration,
                error_message=f"Unexpected error: {e}",
            )

    def _parse_result(
        self,
        returncode: int,
        stdout: str,
        stderr: str,
        duration: float,
    ) -> VerificationResult:
        """
        Parse Apalache output to determine verification result.

        Apalache return codes:
        - 0: Verification passed (no violations found)
        - 12: Counterexample found (property violation)
        - Other: Error or internal failure

        Args:
            returncode: Process return code
            stdout: Standard output
            stderr: Standard error
            duration: Execution duration

        Returns:
            VerificationResult
        """
        # Check for PASS (no violations)
        if returncode == 0 and "No violation found" in stdout:
            return VerificationResult(
                status=VerificationStatus.PASS,
                duration_seconds=duration,
                stdout=stdout,
                stderr=stderr,
            )

        # Check for FAIL (counterexample found)
        if returncode == 12 or "Counterexample found" in stdout:
            violated_property = self._extract_violated_property(stdout)
            counterexample = self._extract_counterexample(stdout)
            return VerificationResult(
                status=VerificationStatus.FAIL,
                duration_seconds=duration,
                counterexample=counterexample,
                violated_property=violated_property,
                stdout=stdout,
                stderr=stderr,
            )

        # Error cases
        return VerificationResult(
            status=VerificationStatus.ERROR,
            duration_seconds=duration,
            error_message=f"Apalache failed with code {returncode}",
            stdout=stdout,
            stderr=stderr,
        )

    def _extract_violated_property(self, output: str) -> str | None:
        """
        Extract the name of the violated property from Apalache output.

        Args:
            output: Apalache stdout

        Returns:
            Property name or None
        """
        # Look for patterns like "Invariant foo_Invariant violated"
        match = re.search(r"Invariant\s+(\w+)\s+violated", output)
        if match:
            return match.group(1)

        # Look for "Checking invariant <name>"
        match = re.search(r"Checking invariant\s+(\w+)", output)
        if match:
            return match.group(1)

        return None

    def _extract_counterexample(self, output: str) -> list[CounterexampleState] | None:
        """
        Extract counterexample trace from Apalache output.

        Apalache outputs counterexamples in a structured format with state
        numbers and variable assignments. We parse this into a list of states.

        Args:
            output: Apalache stdout

        Returns:
            List of CounterexampleState or None if no counterexample found
        """
        # Look for "State N:" patterns
        state_pattern = re.compile(r"State\s+(\d+):", re.MULTILINE)
        states = []

        # Find all state markers
        state_matches = list(state_pattern.finditer(output))
        if not state_matches:
            return None

        for i, match in enumerate(state_matches):
            step = int(match.group(1))
            start_pos = match.end()

            # Find the end of this state (next state or end of string)
            if i + 1 < len(state_matches):
                end_pos = state_matches[i + 1].start()
            else:
                end_pos = len(output)

            state_text = output[start_pos:end_pos].strip()

            # Parse variable assignments (simplified - real parsing is complex)
            variables = self._parse_state_variables(state_text)

            states.append(
                CounterexampleState(
                    step=step,
                    variables=variables,
                    description=f"State {step}",
                )
            )

        return states if states else None

    def _parse_state_variables(self, state_text: str) -> dict[str, Any]:
        """
        Parse variable assignments from a state description.

        This is a simplified parser - real Apalache output is more complex.

        Args:
            state_text: Text of a single state

        Returns:
            Dictionary of variable names to values
        """
        variables: dict[str, Any] = {}

        # Look for lines like "variable_name = value"
        for line in state_text.split("\n"):
            line = line.strip()
            if "=" in line:
                parts = line.split("=", 1)
                if len(parts) == 2:
                    var_name = parts[0].strip()
                    var_value = parts[1].strip()
                    # Store as string - proper parsing would convert to appropriate types
                    variables[var_name] = var_value

        return variables
