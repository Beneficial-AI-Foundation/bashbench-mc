"""Integration tests for verification pipeline."""

from unittest.mock import Mock, patch

import pytest

from bbmc.core.dsl import Command, Plan
from bbmc.core.state import AbstractState, User
from bbmc.io.modelchecker import VerificationResult, VerificationStatus
from bbmc.io.snapshot import ConcreteSnapshot
from bbmc.pipeline import (
    PipelineResult,
    PipelineStage,
    VerificationPipeline,
)


@pytest.fixture
def sample_plan_yaml():
    """Sample plan YAML for testing."""
    return """
version: 1
intent: "Test plan for integration testing"
constraints:
  - "never remove last sudoer"
plan:
  - cmd: useradd
    args:
      name: "alice"
"""


@pytest.fixture
def mock_model_checker():
    """Mock model checker that always succeeds."""
    mock = Mock()
    mock.check.return_value = VerificationResult(
        status=VerificationStatus.PASS,
        duration_seconds=1.0,
    )
    return mock


@pytest.fixture
def mock_snapshot():
    """Mock snapshot with minimal data."""
    return ConcreteSnapshot(
        users_passwd="root:x:0:0::/root:/bin/bash",
        users_group="root:x:0:",
        systemctl_output="[]",
        ufw_status="",
        file_stats={},
        packages="",
    )


class TestPipelineResult:
    """Tests for PipelineResult model."""

    def test_succeeded_true(self):
        """Test succeeded property when all conditions met."""
        plan = Plan(
            version=1,
            intent="Test plan for success",
            plan=[Command(cmd="useradd", args={"name": "alice"})],
        )
        result = PipelineResult(
            plan=plan,
            stage_reached=PipelineStage.COMPLETE,
            verification_result=VerificationResult(
                status=VerificationStatus.PASS,
                duration_seconds=1.0,
            ),
        )
        assert result.succeeded is True

    def test_succeeded_false_not_complete(self):
        """Test succeeded property when stage not complete."""
        plan = Plan(
            version=1,
            intent="Test plan for incomplete",
            plan=[Command(cmd="useradd", args={"name": "alice"})],
        )
        result = PipelineResult(
            plan=plan,
            stage_reached=PipelineStage.MODEL_CHECK,
            verification_result=VerificationResult(
                status=VerificationStatus.PASS,
                duration_seconds=1.0,
            ),
        )
        assert result.succeeded is False

    def test_succeeded_false_verification_failed(self):
        """Test succeeded property when verification failed."""
        plan = Plan(
            version=1,
            intent="Test plan for failure",
            plan=[Command(cmd="useradd", args={"name": "alice"})],
        )
        result = PipelineResult(
            plan=plan,
            stage_reached=PipelineStage.COMPLETE,
            verification_result=VerificationResult(
                status=VerificationStatus.FAIL,
                duration_seconds=1.0,
                error_message="Property violated",
            ),
        )
        assert result.succeeded is False


class TestVerificationPipeline:
    """Tests for VerificationPipeline."""

    def test_init(self, mock_model_checker, tmp_path):
        """Test pipeline initialization."""
        output_dir = tmp_path / "artifacts"
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=output_dir,
        )

        assert pipeline.model_checker == mock_model_checker
        assert pipeline.output_dir == output_dir
        assert output_dir.exists()  # Should be created

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    def test_pipeline_success_auto_approve(
        self,
        mock_parse_snapshot,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test successful pipeline run with auto-approval."""
        # Setup mocks
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={"root": User(name="root", uid=0, gid=0)},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        assert result.stage_reached == PipelineStage.COMPLETE
        assert result.approved_for_execution is True
        assert result.error is None
        assert result.succeeded is True

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    @patch("builtins.input", return_value="yes")
    def test_pipeline_success_human_approval(
        self,
        mock_input,
        mock_parse_snapshot,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test successful pipeline run with human approval."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={"root": User(name="root", uid=0, gid=0)},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=False,
        )

        assert result.stage_reached == PipelineStage.COMPLETE
        assert result.approved_for_execution is True
        mock_input.assert_called_once()

    def test_pipeline_failure_parse(self, mock_model_checker, tmp_path):
        """Test pipeline failure at parse stage."""
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml="invalid yaml {{{",
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        assert result.stage_reached == PipelineStage.PARSE
        assert result.error is not None
        if result.error is not None:
            assert "parse" in result.error.lower()
        assert result.succeeded is False

    @patch("bbmc.pipeline.capture_state")
    def test_pipeline_failure_snapshot(
        self,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline failure at snapshot stage."""
        mock_capture_state.side_effect = Exception("Snapshot failed")

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        assert result.stage_reached == PipelineStage.SNAPSHOT
        assert result.error is not None
        if result.error is not None:
            assert "snapshot" in result.error.lower()

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    def test_pipeline_failure_compile(
        self,
        mock_parse_snapshot,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline failure at compile stage."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        # Make output_dir non-writable to force compile failure
        bad_output_dir = tmp_path / "readonly"
        bad_output_dir.mkdir()
        bad_output_dir.chmod(0o444)

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=bad_output_dir,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        # Reset permissions for cleanup
        bad_output_dir.chmod(0o755)

        assert result.stage_reached == PipelineStage.COMPILE
        assert result.error is not None
        if result.error is not None:
            assert "compilation" in result.error.lower()

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    def test_pipeline_failure_model_check(
        self,
        mock_parse_snapshot,
        mock_capture_state,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline failure at model check stage."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        # Model checker that raises exception
        failing_checker = Mock()
        failing_checker.check.side_effect = Exception("Model check failed")

        pipeline = VerificationPipeline(
            model_checker=failing_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        assert result.stage_reached == PipelineStage.MODEL_CHECK
        assert result.error is not None
        if result.error is not None:
            assert "model checking" in result.error.lower()

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    def test_pipeline_verification_violation(
        self,
        mock_parse_snapshot,
        mock_capture_state,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline when property is violated."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        # Model checker that reports violation
        failing_checker = Mock()
        failing_checker.check.return_value = VerificationResult(
            status=VerificationStatus.FAIL,
            duration_seconds=1.0,
            error_message="Property violation",
            counterexample=[],
        )

        pipeline = VerificationPipeline(
            model_checker=failing_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
        )

        assert result.stage_reached == PipelineStage.MODEL_CHECK
        assert result.approved_for_execution is False
        if result.error is not None:
            assert "violation" in result.error.lower()
        assert result.verification_result is not None
        assert result.verification_result.passed is False

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    @patch("builtins.input", return_value="no")
    def test_pipeline_human_rejection(
        self,
        mock_input,
        mock_parse_snapshot,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline when human rejects at gate."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=False,
        )

        assert result.stage_reached == PipelineStage.HUMAN_GATE
        assert result.approved_for_execution is False
        if result.error is not None:
            assert "denied" in result.error.lower()

    @patch("bbmc.pipeline.capture_state")
    @patch("bbmc.pipeline.parse_snapshot")
    def test_pipeline_timeout(
        self,
        mock_parse_snapshot,
        mock_capture_state,
        mock_model_checker,
        sample_plan_yaml,
        tmp_path,
    ):
        """Test pipeline with custom snapshot timeout."""
        mock_capture_state.return_value = Mock()
        mock_parse_snapshot.return_value = AbstractState(
            users={},
            services={},
            firewall_rules=frozenset(),
            files={},
            packages={},
        )

        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        result = pipeline.run(
            plan_yaml=sample_plan_yaml,
            properties=[],
            allowlist_paths=[],
            auto_approve=True,
            snapshot_timeout=10,
        )

        # Check that capture_state was called with correct timeout
        mock_capture_state.assert_called_once()
        call_kwargs = mock_capture_state.call_args[1]
        assert call_kwargs["timeout_per_cmd"] == 10

        assert result.succeeded is True


class TestPromptHumanApproval:
    """Tests for human approval prompt."""

    @patch("builtins.input", return_value="yes")
    def test_approval_yes(self, mock_input, mock_model_checker, tmp_path):
        """Test approval with 'yes' response."""
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        plan = Plan(
            version=1,
            intent="Test plan for approval",
            plan=[Command(cmd="useradd", args={"name": "alice"})],
        )

        verification_result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.0,
        )

        approved = pipeline._prompt_human_approval(plan, verification_result)
        assert approved is True

    @patch("builtins.input", return_value="y")
    def test_approval_y(self, mock_input, mock_model_checker, tmp_path):
        """Test approval with 'y' response."""
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        plan = Plan(
            version=1,
            intent="Test plan for approval",
            plan=[Command(cmd="useradd", args={"name": "alice"})],
        )

        verification_result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.0,
        )

        approved = pipeline._prompt_human_approval(plan, verification_result)
        assert approved is True

    @patch("builtins.input", return_value="no")
    def test_approval_no(self, mock_input, mock_model_checker, tmp_path):
        """Test rejection with 'no' response."""
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        plan = Plan(
            version=1,
            intent="Test plan for rejection",
            constraints=["never remove last sudoer"],
            plan=[Command(cmd="useradd", args={"name": "test"})],
        )

        verification_result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.0,
        )

        approved = pipeline._prompt_human_approval(plan, verification_result)
        assert approved is False

    @patch("builtins.input", return_value="invalid")
    def test_approval_invalid(self, mock_input, mock_model_checker, tmp_path):
        """Test rejection with invalid response."""
        pipeline = VerificationPipeline(
            model_checker=mock_model_checker,
            output_dir=tmp_path,
        )

        plan = Plan(
            version=1,
            intent="Test plan for rejection",
            constraints=["never remove last sudoer"],
            plan=[Command(cmd="useradd", args={"name": "test"})],
        )

        verification_result = VerificationResult(
            status=VerificationStatus.PASS,
            duration_seconds=1.0,
        )

        approved = pipeline._prompt_human_approval(plan, verification_result)
        assert approved is False
