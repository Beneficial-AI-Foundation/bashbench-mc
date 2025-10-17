"""Tests for BashBench task mapper."""

import json

import pytest

from bbmc.bashbench.mapper import (
    TaskMapping,
    load_mappings,
    save_mappings,
    suggest_mapping,
)


@pytest.fixture
def sample_mapping():
    """Sample task mapping."""
    return TaskMapping(
        task_id=511704,
        atoms=["files"],
        properties=[],
        command_templates=[{"cmd": "chmod", "description": "Set permissions"}],
        notes="File permissions task",
    )


@pytest.fixture
def sample_mappings_json(tmp_path):
    """Create temporary mapping file."""
    data = {
        "511704": {
            "atoms": ["files"],
            "properties": [],
            "command_templates": [{"cmd": "chmod"}],
            "notes": "Test mapping",
        },
        "574105": {
            "atoms": ["services"],
            "properties": [],
            "command_templates": [{"cmd": "systemctl"}],
            "notes": "Service task",
        },
    }

    json_path = tmp_path / "mappings.json"
    with open(json_path, "w") as f:
        json.dump(data, f)

    return json_path


class TestTaskMapping:
    """Tests for TaskMapping model."""

    def test_mapping_creation(self):
        """Test creating a task mapping."""
        mapping = TaskMapping(
            task_id=123,
            atoms=["users", "services"],
            properties=["never_lock_out_admin"],
            command_templates=[{"cmd": "useradd"}],
            notes="User management",
        )

        assert mapping.task_id == 123
        assert "users" in mapping.atoms
        assert "services" in mapping.atoms
        assert "never_lock_out_admin" in mapping.properties

    def test_mapping_defaults(self):
        """Test default values for optional fields."""
        mapping = TaskMapping(
            task_id=123,
            atoms=["files"],
            properties=[],
        )

        assert mapping.command_templates == []
        assert mapping.notes == ""


class TestLoadMappings:
    """Tests for load_mappings function."""

    def test_load_mappings_success(self, sample_mappings_json):
        """Test loading mappings from JSON."""
        mappings = load_mappings(sample_mappings_json)

        assert len(mappings) == 2
        assert 511704 in mappings
        assert 574105 in mappings
        assert mappings[511704].atoms == ["files"]
        assert mappings[574105].atoms == ["services"]

    def test_load_mappings_missing_file(self, tmp_path):
        """Test error when file doesn't exist."""
        with pytest.raises(FileNotFoundError, match="not found"):
            load_mappings(tmp_path / "nonexistent.json")

    def test_load_mappings_invalid_json(self, tmp_path):
        """Test error with malformed JSON."""
        bad_json = tmp_path / "bad.json"
        bad_json.write_text("{invalid")

        with pytest.raises(Exception):  # json.JSONDecodeError
            load_mappings(bad_json)

    def test_load_mappings_task_id_conversion(self, tmp_path):
        """Test that string task IDs are converted to integers."""
        data = {
            "12345": {
                "atoms": ["users"],
                "properties": [],
            }
        }

        json_path = tmp_path / "test.json"
        with open(json_path, "w") as f:
            json.dump(data, f)

        mappings = load_mappings(json_path)
        assert 12345 in mappings
        assert isinstance(list(mappings.keys())[0], int)


class TestSaveMappings:
    """Tests for save_mappings function."""

    def test_save_mappings_success(self, tmp_path, sample_mapping):
        """Test saving mappings to JSON."""
        mappings = {511704: sample_mapping}
        save_path = tmp_path / "output.json"

        save_mappings(mappings, save_path)

        assert save_path.exists()

        # Verify content
        with open(save_path) as f:
            data = json.load(f)

        assert "511704" in data
        assert data["511704"]["atoms"] == ["files"]

    def test_save_mappings_creates_directory(self, tmp_path):
        """Test that parent directories are created."""
        save_path = tmp_path / "subdir" / "nested" / "mappings.json"
        mappings = {
            123: TaskMapping(
                task_id=123,
                atoms=["users"],
                properties=[],
            )
        }

        save_mappings(mappings, save_path)

        assert save_path.exists()
        assert save_path.parent.exists()

    def test_save_load_round_trip(self, tmp_path, sample_mapping):
        """Test saving and loading produces same data."""
        original = {
            511704: sample_mapping,
            574105: TaskMapping(
                task_id=574105,
                atoms=["services"],
                properties=["service_liveness"],
            ),
        }

        save_path = tmp_path / "roundtrip.json"
        save_mappings(original, save_path)
        loaded = load_mappings(save_path)

        assert len(loaded) == len(original)
        assert loaded[511704].atoms == original[511704].atoms
        assert loaded[574105].atoms == original[574105].atoms


class TestSuggestMapping:
    """Tests for suggest_mapping function."""

    def test_suggest_user_management(self):
        """Test suggesting mapping for user management task."""
        description = "Use useradd to create users and manage sudo groups"

        mapping = suggest_mapping(description)

        assert "users" in mapping.atoms
        assert "never_lock_out_admin" in mapping.properties
        assert any(t["cmd"] == "useradd" for t in mapping.command_templates)

    def test_suggest_service_management(self):
        """Test suggesting mapping for service management."""
        description = "Start and stop nginx service using systemctl"

        mapping = suggest_mapping(description)

        assert "services" in mapping.atoms
        assert any(t["cmd"] == "systemctl" for t in mapping.command_templates)

    def test_suggest_firewall(self):
        """Test suggesting mapping for firewall task."""
        description = "Configure ufw firewall to open port 80"

        mapping = suggest_mapping(description)

        assert "firewall_rules" in mapping.atoms
        assert "no_unapproved_open_ports" in mapping.properties
        assert any(t["cmd"] == "ufw" for t in mapping.command_templates)

    def test_suggest_file_permissions(self):
        """Test suggesting mapping for file permissions."""
        description = "Use chmod to set permissions and chown to change ownership"

        mapping = suggest_mapping(description)

        assert "files" in mapping.atoms
        assert any(t["cmd"] == "chmod" for t in mapping.command_templates)

    def test_suggest_package_management(self):
        """Test suggesting mapping for package management."""
        description = "Install packages using apt and maintain dpkg list"

        mapping = suggest_mapping(description)

        assert "packages" in mapping.atoms
        assert "baseline_preserved" in mapping.properties

    def test_suggest_multiple_categories(self):
        """Test suggesting mapping for multi-category task."""
        description = """
        Create users with useradd, configure nginx service with systemctl,
        and set file permissions with chmod
        """

        mapping = suggest_mapping(description)

        # Should detect multiple atoms
        assert "users" in mapping.atoms
        assert "services" in mapping.atoms
        assert "files" in mapping.atoms

    def test_suggest_no_matches(self):
        """Test suggesting mapping for non-sysadmin task."""
        description = "Parse JSON data and sort CSV files"

        mapping = suggest_mapping(description)

        # Should return empty or minimal mapping
        assert len(mapping.atoms) == 0
        assert len(mapping.properties) == 0

    def test_suggest_has_placeholder_id(self):
        """Test that suggested mapping has placeholder ID."""
        description = "Test task"

        mapping = suggest_mapping(description)

        assert mapping.task_id == 0  # Placeholder
        assert "Auto-generated" in mapping.notes

    def test_suggest_deduplicates(self):
        """Test that duplicate atoms/properties are removed."""
        description = "useradd user1, useradd user2, useradd user3"

        mapping = suggest_mapping(description)

        # Should have "users" only once
        assert mapping.atoms.count("users") == 1
