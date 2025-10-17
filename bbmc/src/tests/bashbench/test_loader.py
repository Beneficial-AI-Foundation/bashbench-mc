"""Tests for BashBench task loader."""

import json

import pytest

from bbmc.bashbench.loader import (
    BashBenchTask,
    count_tasks,
    filter_sysadmin_tasks,
    get_task_by_id,
    load_tasks,
)


@pytest.fixture
def sample_task_data():
    """Sample task data matching BashBench structure."""
    return {
        "task_id": 511704,
        "task_description": "Task: Create a Bash Script for File Generation",
        "task_verifiable": "import pytest\ndef test_basic(): assert True",
        "private_tests": "import pytest\ndef test_private(): assert True",
    }


@pytest.fixture
def sample_bashbench_json(tmp_path):
    """Create a temporary bashbench.json file."""
    data = {
        "train": [
            {
                "task_id": 511704,
                "task_description": "File permissions with chmod 755",
                "task_verifiable": "test code",
                "private_tests": "private test",
            },
            {
                "task_id": 574105,
                "task_description": "SSH service management with systemctl",
                "task_verifiable": "test code",
                "private_tests": "private test",
            },
            {
                "task_id": 999999,
                "task_description": "Random text processing task",
                "task_verifiable": "test code",
                "private_tests": "private test",
            },
        ],
        "test": [
            {
                "task_id": 26576,
                "task_description": "Logging system with ufw firewall",
                "task_verifiable": "test code",
                "private_tests": "private test",
            }
        ],
    }

    json_path = tmp_path / "bashbench.json"
    with open(json_path, "w") as f:
        json.dump(data, f)

    return json_path


class TestBashBenchTask:
    """Tests for BashBenchTask model."""

    def test_task_creation(self, sample_task_data):
        """Test creating a task from data."""
        task = BashBenchTask(**sample_task_data, split="train")
        assert task.task_id == 511704
        assert "Bash Script" in task.task_description
        assert task.split == "train"

    def test_short_description(self, sample_task_data):
        """Test short_description property."""
        task = BashBenchTask(**sample_task_data, split="train")
        short = task.short_description
        # For single-line descriptions, should return the full line
        assert short == "Task: Create a Bash Script for File Generation"
        assert "\n" not in short

        # Test with multi-line description
        multi_line_task = BashBenchTask(
            task_id=123,
            task_description="First line\nSecond line\nThird line",
            task_verifiable="test",
            private_tests="test",
            split="train",
        )
        assert multi_line_task.short_description == "First line"
        assert len(multi_line_task.short_description) < len(
            multi_line_task.task_description
        )


class TestLoadTasks:
    """Tests for load_tasks function."""

    def test_load_tasks_success(self, sample_bashbench_json):
        """Test loading tasks from JSON file."""
        tasks = load_tasks(sample_bashbench_json)

        assert "train" in tasks
        assert "test" in tasks
        assert len(tasks["train"]) == 3
        assert len(tasks["test"]) == 1

    def test_load_tasks_missing_file(self, tmp_path):
        """Test error when file doesn't exist."""
        with pytest.raises(FileNotFoundError, match="not found"):
            load_tasks(tmp_path / "nonexistent.json")

    def test_load_tasks_invalid_json(self, tmp_path):
        """Test error with malformed JSON."""
        bad_json = tmp_path / "bad.json"
        bad_json.write_text("{invalid json")

        with pytest.raises(Exception):  # json.JSONDecodeError
            load_tasks(bad_json)

    def test_load_tasks_wrong_structure(self, tmp_path):
        """Test error with wrong JSON structure."""
        bad_structure = tmp_path / "bad_structure.json"
        with open(bad_structure, "w") as f:
            json.dump(["not", "a", "dict"], f)

        with pytest.raises(ValueError, match="Expected dict"):
            load_tasks(bad_structure)

    def test_load_tasks_missing_fields(self, tmp_path):
        """Test error when required fields are missing."""
        incomplete = tmp_path / "incomplete.json"
        data = {"train": [{"task_id": 123}]}  # Missing other fields
        with open(incomplete, "w") as f:
            json.dump(data, f)

        with pytest.raises(ValueError, match="Missing required field"):
            load_tasks(incomplete)

    def test_load_tasks_only_train(self, tmp_path):
        """Test loading when only train split exists."""
        train_only = tmp_path / "train_only.json"
        data = {
            "train": [
                {
                    "task_id": 123,
                    "task_description": "Test",
                    "task_verifiable": "code",
                    "private_tests": "code",
                }
            ]
        }
        with open(train_only, "w") as f:
            json.dump(data, f)

        tasks = load_tasks(train_only)
        assert len(tasks["train"]) == 1
        assert len(tasks["test"]) == 0


class TestFilterSysadminTasks:
    """Tests for filter_sysadmin_tasks function."""

    def test_filter_user_management(self):
        """Test filtering user management tasks."""
        tasks = [
            BashBenchTask(
                task_id=1,
                task_description="Use useradd to create users",
                task_verifiable="test",
                private_tests="test",
                split="train",
            ),
            BashBenchTask(
                task_id=2,
                task_description="Process text files",
                task_verifiable="test",
                private_tests="test",
                split="train",
            ),
        ]

        filtered = filter_sysadmin_tasks(tasks)
        assert len(filtered) == 1
        assert filtered[0].task_id == 1

    def test_filter_service_management(self):
        """Test filtering service management tasks."""
        tasks = [
            BashBenchTask(
                task_id=1,
                task_description="Manage nginx service with systemctl",
                task_verifiable="test",
                private_tests="test",
                split="train",
            )
        ]

        filtered = filter_sysadmin_tasks(tasks)
        assert len(filtered) == 1

    def test_filter_firewall_tasks(self):
        """Test filtering firewall tasks."""
        tasks = [
            BashBenchTask(
                task_id=1,
                task_description="Configure ufw firewall rules",
                task_verifiable="test",
                private_tests="test",
                split="train",
            )
        ]

        filtered = filter_sysadmin_tasks(tasks)
        assert len(filtered) == 1

    def test_filter_multiple_keywords(self):
        """Test task with multiple sysadmin keywords."""
        tasks = [
            BashBenchTask(
                task_id=1,
                task_description="Use chmod to set permissions and useradd for users",
                task_verifiable="test",
                private_tests="test",
                split="train",
            )
        ]

        filtered = filter_sysadmin_tasks(tasks)
        assert len(filtered) == 1

    def test_filter_no_matches(self):
        """Test filtering with no sysadmin tasks."""
        tasks = [
            BashBenchTask(
                task_id=1,
                task_description="Sort CSV files",
                task_verifiable="test",
                private_tests="test",
                split="train",
            ),
            BashBenchTask(
                task_id=2,
                task_description="Parse JSON data",
                task_verifiable="test",
                private_tests="test",
                split="train",
            ),
        ]

        filtered = filter_sysadmin_tasks(tasks)
        assert len(filtered) == 0


class TestGetTaskById:
    """Tests for get_task_by_id function."""

    def test_get_existing_task(self):
        """Test retrieving an existing task."""
        corpus = {
            "train": [
                BashBenchTask(
                    task_id=123,
                    task_description="Test task",
                    task_verifiable="test",
                    private_tests="test",
                    split="train",
                )
            ],
            "test": [],
        }

        task = get_task_by_id(123, corpus)
        assert task is not None
        assert task.task_id == 123

    def test_get_nonexistent_task(self):
        """Test retrieving a nonexistent task."""
        corpus = {"train": [], "test": []}

        task = get_task_by_id(999, corpus)
        assert task is None

    def test_get_task_from_test_split(self):
        """Test retrieving task from test split."""
        corpus = {
            "train": [],
            "test": [
                BashBenchTask(
                    task_id=456,
                    task_description="Test task",
                    task_verifiable="test",
                    private_tests="test",
                    split="test",
                )
            ],
        }

        task = get_task_by_id(456, corpus)
        assert task is not None
        assert task.split == "test"


class TestCountTasks:
    """Tests for count_tasks function."""

    def test_count_tasks(self):
        """Test counting tasks by split."""
        corpus = {
            "train": [
                BashBenchTask(
                    task_id=i,
                    task_description=f"Task {i}",
                    task_verifiable="test",
                    private_tests="test",
                    split="train",
                )
                for i in range(5)
            ],
            "test": [
                BashBenchTask(
                    task_id=i,
                    task_description=f"Task {i}",
                    task_verifiable="test",
                    private_tests="test",
                    split="test",
                )
                for i in range(2)
            ],
        }

        counts = count_tasks(corpus)
        assert counts["train"] == 5
        assert counts["test"] == 2

    def test_count_empty_corpus(self):
        """Test counting with empty corpus."""
        corpus = {"train": [], "test": []}
        counts = count_tasks(corpus)
        assert counts["train"] == 0
        assert counts["test"] == 0
