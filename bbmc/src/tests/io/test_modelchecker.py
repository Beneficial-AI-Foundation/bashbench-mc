"""
Tests for model checker integration.
"""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbmc.io.modelchecker import (
    ApalacheChecker,
    CounterexampleState,
    VerificationResult,
    VerificationStatus,
)


class TestVerificationResult:
    """Tests for VerificationResult model."""

    def test_passed_property(self) -> None:
        """Test passed property returns True for PASS status."""
        result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.5,
        )
        assert result.passed is True

    def test_passed_property_false(self) -> None:
        """Test passed property returns False for non-PASS status."""
        result = VerificationResult(
            status=VerificationStatus.FAIL,
            duration_seconds=1.5,
        )
        assert result.passed is False

    def test_has_counterexample(self) -> None:
        """Test has_counterexample property."""
        result = VerificationResult(
            status=VerificationStatus.FAIL,
            duration_seconds=1.5,
            counterexample=[
                CounterexampleState(step=0, variables={"x": "1"}),
                CounterexampleState(step=1, variables={"x": "2"}),
            ],
        )
        assert result.has_counterexample is True

    def test_no_counterexample(self) -> None:
        """Test has_counterexample returns False when no counterexample."""
        result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.5,
        )
        assert result.has_counterexample is False


class TestApalacheChecker:
    """Tests for ApalacheChecker."""

    @pytest.fixture
    def checker(self, mocker) -> ApalacheChecker:
        """Create ApalacheChecker with mocked Docker check."""
        # Mock the Docker availability check
        mocker.patch(
            "subprocess.run",
            return_value=MagicMock(returncode=0, stdout="Docker version 20.10.0"),
        )
        return ApalacheChecker()

    @pytest.fixture
    def temp_spec(self, tmp_path: Path) -> Path:
        """Create a temporary TLA+ spec file."""
        spec_file = tmp_path / "test.tla"
        spec_file.write_text(
            """
---- MODULE Test ----
VARIABLE x
Init == x = 0
Next == x' = x + 1
Inv == x < 10
====
"""
        )
        return spec_file

    def test_initialization_docker_available(self, mocker) -> None:
        """Test initialization succeeds when Docker is available."""
        mocker.patch(
            "subprocess.run",
            return_value=MagicMock(returncode=0, stdout="Docker version 20.10.0"),
        )
        checker = ApalacheChecker()
        assert checker.docker_image == "ghcr.io/apalache-mc/apalache:latest"

    def test_initialization_docker_unavailable(self, mocker) -> None:
        """Test initialization fails when Docker is not available."""
        mocker.patch(
            "subprocess.run",
            return_value=MagicMock(returncode=1, stderr="Docker not found"),
        )
        with pytest.raises(RuntimeError, match="Docker is not available"):
            ApalacheChecker()

    def test_check_spec_not_found(self, checker: ApalacheChecker) -> None:
        """Test check raises FileNotFoundError for missing spec."""
        with pytest.raises(FileNotFoundError):
            checker.check(Path("/nonexistent/spec.tla"))

    def test_check_pass(
        self,
        checker: ApalacheChecker,
        temp_spec: Path,
        mocker,
    ) -> None:
        """Test successful verification (PASS)."""
        # Mock the Docker run command
        mock_run = mocker.patch("subprocess.run")
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="No violation found",
            stderr="",
        )

        result = checker.check(temp_spec, timeout_seconds=60)

        assert result.status == VerificationStatus.PASS
        assert result.passed is True
        assert result.counterexample is None
        assert result.duration_seconds > 0

        # Verify Docker command was called correctly
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert call_args[0] == "docker"
        assert call_args[1] == "run"
        assert "--rm" in call_args
        assert "check" in call_args

    def test_check_fail_with_counterexample(
        self,
        checker: ApalacheChecker,
        temp_spec: Path,
        mocker,
    ) -> None:
        """Test verification failure with counterexample."""
        mock_run = mocker.patch("subprocess.run")
        mock_run.return_value = MagicMock(
            returncode=12,
            stdout="""
Counterexample found
Invariant Inv violated

State 0:
x = 0

State 1:
x = 10
""",
            stderr="",
        )

        result = checker.check(temp_spec, timeout_seconds=60)

        assert result.status == VerificationStatus.FAIL
        assert result.passed is False
        assert result.has_counterexample is True
        assert result.violated_property == "Inv"
        if result.counterexample is not None:
            assert len(result.counterexample) == 2
            assert result.counterexample[0].step == 0
            assert result.counterexample[1].step == 1

    def test_check_timeout(
        self,
        checker: ApalacheChecker,
        temp_spec: Path,
        mocker,
    ) -> None:
        """Test verification timeout."""
        mock_run = mocker.patch("subprocess.run")
        mock_run.side_effect = Exception("timeout")  # Simulate timeout

        result = checker.check(temp_spec, timeout_seconds=1)

        assert result.status == VerificationStatus.ERROR
        if result.error_message is not None:
            assert "Unexpected error" in result.error_message

    def test_check_error(
        self,
        checker: ApalacheChecker,
        temp_spec: Path,
        mocker,
    ) -> None:
        """Test verification error (e.g., malformed spec)."""
        mock_run = mocker.patch("subprocess.run")
        mock_run.return_value = MagicMock(
            returncode=99,
            stdout="",
            stderr="Parse error in TLA+ spec",
        )

        result = checker.check(temp_spec, timeout_seconds=60)

        assert result.status == VerificationStatus.ERROR
        assert result.passed is False
        if result.error_message is not None:
            assert "Apalache failed with code 99" in result.error_message

    def test_parse_violated_property(self, checker: ApalacheChecker) -> None:
        """Test extraction of violated property name."""
        output = "Invariant never_lock_out_admin_Invariant violated"
        prop = checker._extract_violated_property(output)
        assert prop == "never_lock_out_admin_Invariant"

    def test_parse_violated_property_checking(self, checker: ApalacheChecker) -> None:
        """Test extraction from 'Checking invariant' line."""
        output = "Checking invariant foo_bar"
        prop = checker._extract_violated_property(output)
        assert prop == "foo_bar"

    def test_parse_violated_property_not_found(self, checker: ApalacheChecker) -> None:
        """Test extraction returns None when no property found."""
        output = "Some random output"
        prop = checker._extract_violated_property(output)
        assert prop is None

    def test_extract_counterexample_no_states(self, checker: ApalacheChecker) -> None:
        """Test counterexample extraction with no states."""
        output = "No counterexample here"
        ce = checker._extract_counterexample(output)
        assert ce is None

    def test_extract_counterexample_multiple_states(
        self, checker: ApalacheChecker
    ) -> None:
        """Test counterexample extraction with multiple states."""
        output = """
State 0:
x = 0
y = 1

State 1:
x = 1
y = 2

State 2:
x = 2
y = 3
"""
        ce = checker._extract_counterexample(output)
        assert ce is not None
        assert len(ce) == 3
        assert ce[0].step == 0
        assert ce[1].step == 1
        assert ce[2].step == 2

    def test_parse_state_variables(self, checker: ApalacheChecker) -> None:
        """Test parsing of state variables."""
        state_text = """
x = 42
sudoers_count = 1
step = 0
"""
        variables = checker._parse_state_variables(state_text)
        assert variables["x"] == "42"
        assert variables["sudoers_count"] == "1"
        assert variables["step"] == "0"

    def test_parse_state_variables_empty(self, checker: ApalacheChecker) -> None:
        """Test parsing empty state."""
        variables = checker._parse_state_variables("")
        assert variables == {}


class TestModelCheckerProtocol:
    """Tests that ApalacheChecker conforms to ModelChecker protocol."""

    def test_apalache_implements_protocol(self, mocker) -> None:
        """Test that ApalacheChecker has check method."""
        mocker.patch(
            "subprocess.run",
            return_value=MagicMock(returncode=0, stdout="Docker version 20.10.0"),
        )
        checker = ApalacheChecker()
        assert hasattr(checker, "check")
        assert callable(checker.check)
