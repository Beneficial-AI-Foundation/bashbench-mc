"""Tests for OS state snapshot capture and parsing."""

import subprocess
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

import pytest

from bbmc.core.state import AbstractState
from bbmc.io.snapshot import (
    ConcreteSnapshot,
    SnapshotError,
    SnapshotPermissionError,
    SnapshotTimeoutError,
    _parse_dpkg_list,
    _parse_passwd_group,
    _parse_rpm_list,
    _parse_stat_output,
    _parse_systemctl_json,
    _parse_ufw_status,
    capture_state,
    parse_snapshot,
)


class TestConcreteSnapshot:
    """Tests for ConcreteSnapshot model."""

    def test_create_snapshot(self):
        """Test creating a ConcreteSnapshot."""
        snapshot = ConcreteSnapshot(
            users_passwd="root:x:0:0::/root:/bin/bash",
            users_group="root:x:0:",
            systemctl_output="[]",
            ufw_status="",
            file_stats={},
            packages="",
        )
        assert snapshot.users_passwd == "root:x:0:0::/root:/bin/bash"
        assert isinstance(snapshot.timestamp, datetime)


class TestParsePasswdGroup:
    """Tests for passwd/group parsing."""

    def test_parse_single_user(self):
        """Test parsing a single user."""
        passwd = "alice:x:1001:1001:Alice:/home/alice:/bin/bash"
        group = "sudo:x:27:alice"
        users = _parse_passwd_group(passwd, group)

        assert len(users) == 1
        assert users[0]["name"] == "alice"
        assert users[0]["uid"] == 1001
        assert users[0]["gid"] == 1001
        assert "sudo" in users[0]["groups"]

    def test_parse_multiple_users(self):
        """Test parsing multiple users."""
        passwd = """root:x:0:0:root:/root:/bin/bash
alice:x:1001:1001::/home/alice:/bin/bash
bob:x:1002:1002::/home/bob:/bin/bash"""
        group = """root:x:0:
sudo:x:27:alice
users:x:100:bob"""
        users = _parse_passwd_group(passwd, group)

        assert len(users) == 3
        assert users[0]["name"] == "root"
        assert users[1]["name"] == "alice"
        assert "sudo" in users[1]["groups"]
        assert users[2]["name"] == "bob"
        assert "users" in users[2]["groups"]

    def test_parse_with_comments(self):
        """Test parsing with comment lines."""
        passwd = """# Comment line
root:x:0:0::/root:/bin/bash"""
        group = """# Group comment
root:x:0:"""
        users = _parse_passwd_group(passwd, group)

        assert len(users) == 1
        assert users[0]["name"] == "root"

    def test_parse_user_no_groups(self):
        """Test parsing user with no additional groups."""
        passwd = "alice:x:1001:1001::/home/alice:/bin/bash"
        group = "users:x:100:"
        users = _parse_passwd_group(passwd, group)

        assert len(users) == 1
        assert users[0]["groups"] == []


class TestParseSystemctlJson:
    """Tests for systemctl JSON parsing."""

    def test_parse_empty_json(self):
        """Test parsing empty JSON."""
        services = _parse_systemctl_json("[]")
        assert services == []

    def test_parse_single_service(self):
        """Test parsing a single service."""
        json_output = """[
  {
    "unit": "nginx.service",
    "load": "loaded",
    "active": "active",
    "sub": "running",
    "description": "nginx",
    "pid": 1234
  }
]"""
        services = _parse_systemctl_json(json_output)

        assert len(services) == 1
        assert services[0]["unit"] == "nginx.service"
        assert services[0]["active"] == "active"
        assert services[0]["sub"] == "running"
        assert services[0]["pid"] == 1234

    def test_parse_multiple_services(self):
        """Test parsing multiple services."""
        json_output = """[
  {
    "unit": "nginx.service",
    "active": "active",
    "sub": "running"
  },
  {
    "unit": "ssh.service",
    "active": "active",
    "sub": "running"
  }
]"""
        services = _parse_systemctl_json(json_output)

        assert len(services) == 2
        assert services[0]["unit"] == "nginx.service"
        assert services[1]["unit"] == "ssh.service"

    def test_parse_invalid_json(self):
        """Test parsing invalid JSON."""
        with pytest.raises(SnapshotError, match="Failed to parse systemctl JSON"):
            _parse_systemctl_json("{invalid json")


class TestParseUfwStatus:
    """Tests for ufw status parsing."""

    def test_parse_empty_status(self):
        """Test parsing empty ufw status."""
        rules = _parse_ufw_status("")
        assert rules == []

    def test_parse_single_rule(self):
        """Test parsing a single rule."""
        ufw_output = """Status: active

     To                         Action      From
     --                         ------      ----
[ 1] 22/tcp                     ALLOW IN    Anywhere"""
        rules = _parse_ufw_status(ufw_output)

        assert len(rules) == 1
        assert rules[0]["port"] == 22
        assert rules[0]["protocol"] == "tcp"
        assert rules[0]["action"] == "allow"
        assert rules[0]["direction"] == "in"

    def test_parse_multiple_rules(self):
        """Test parsing multiple rules."""
        ufw_output = """Status: active

     To                         Action      From
     --                         ------      ----
[ 1] 22/tcp                     ALLOW IN    Anywhere
[ 2] 443/tcp                    ALLOW IN    Anywhere
[ 3] 80/tcp                     DENY IN     Anywhere"""
        rules = _parse_ufw_status(ufw_output)

        assert len(rules) == 3
        assert rules[0]["port"] == 22
        assert rules[1]["port"] == 443
        assert rules[2]["port"] == 80
        assert rules[2]["action"] == "deny"

    def test_parse_with_direction(self):
        """Test parsing rules with different directions."""
        ufw_output = """Status: active

[ 1] 22/tcp                     ALLOW IN    Anywhere
[ 2] 80                         ALLOW OUT   Anywhere"""
        rules = _parse_ufw_status(ufw_output)

        assert len(rules) == 2
        assert rules[0]["direction"] == "in"
        assert rules[1]["direction"] == "out"


class TestParseStatOutput:
    """Tests for stat output parsing."""

    def test_parse_empty_stats(self):
        """Test parsing empty stat output."""
        files = _parse_stat_output({})
        assert files == []

    def test_parse_single_file(self):
        """Test parsing a single file."""
        file_stats = {
            "/etc/nginx/nginx.conf": "/etc/nginx/nginx.conf 644 root root 1024"
        }
        files = _parse_stat_output(file_stats)

        assert len(files) == 1
        assert files[0]["path"] == "/etc/nginx/nginx.conf"
        assert files[0]["mode"] == 0o644
        assert files[0]["owner"] == "root"
        assert files[0]["group"] == "root"
        assert files[0]["size_bytes"] == 1024

    def test_parse_multiple_files(self):
        """Test parsing multiple files."""
        file_stats = {
            "/etc/nginx/nginx.conf": "/etc/nginx/nginx.conf 644 root root 1024",
            "/var/www/html/index.html": "/var/www/html/index.html 664 www-data www-data 2048",
        }
        files = _parse_stat_output(file_stats)

        assert len(files) == 2
        assert files[0]["path"] == "/etc/nginx/nginx.conf"
        assert files[1]["owner"] == "www-data"

    def test_parse_malformed_stat(self):
        """Test parsing malformed stat output."""
        file_stats = {"/bad": "incomplete"}
        files = _parse_stat_output(file_stats)

        # Should skip malformed entries
        assert len(files) == 0


class TestParseDpkgList:
    """Tests for dpkg -l parsing."""

    def test_parse_empty_dpkg(self):
        """Test parsing empty dpkg output."""
        packages = _parse_dpkg_list("")
        assert packages == []

    def test_parse_single_package(self):
        """Test parsing a single package."""
        dpkg_output = """Desired=Unknown/Install/Remove/Purge/Hold
| Status=Not/Inst/Conf-files/Unpacked/halF-conf/Half-inst/trig-aWait/Trig-pend
|/ Err?=(none)/Reinst-required (Status,Err: uppercase=bad)
||/ Name           Version      Architecture Description
+++-==============-============-============-=================================
ii  nginx          1.18.0       amd64        high performance web server"""
        packages = _parse_dpkg_list(dpkg_output)

        assert len(packages) == 1
        assert packages[0]["name"] == "nginx"
        assert packages[0]["version"] == "1.18.0"
        assert packages[0]["installed"] is True

    def test_parse_multiple_packages(self):
        """Test parsing multiple packages."""
        dpkg_output = """ii  nginx          1.18.0       amd64        web server
rc  apache2        2.4.41       amd64        web server (removed)
ii  ufw            0.36         all          firewall"""
        packages = _parse_dpkg_list(dpkg_output)

        assert len(packages) == 3
        assert packages[0]["installed"] is True
        assert packages[1]["installed"] is False  # 'rc' = removed
        assert packages[2]["installed"] is True


class TestParseRpmList:
    """Tests for rpm -qa parsing."""

    def test_parse_empty_rpm(self):
        """Test parsing empty rpm output."""
        packages = _parse_rpm_list("")
        assert packages == []

    def test_parse_single_package(self):
        """Test parsing a single package."""
        rpm_output = "nginx-1.18.0-1.el8.x86_64"
        packages = _parse_rpm_list(rpm_output)

        assert len(packages) == 1
        assert packages[0]["name"] == "nginx"
        assert packages[0]["version"] == "1.18.0-1.el8.x86_64"
        assert packages[0]["installed"] is True

    def test_parse_multiple_packages(self):
        """Test parsing multiple packages."""
        rpm_output = """nginx-1.18.0-1.el8.x86_64
kernel-5.4.0-42.el8.x86_64
systemd-239-45.el8.x86_64"""
        packages = _parse_rpm_list(rpm_output)

        assert len(packages) == 3
        assert packages[0]["name"] == "nginx"
        assert packages[1]["name"] == "kernel"
        assert packages[2]["name"] == "systemd"


class TestCaptureState:
    """Tests for capture_state function."""

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_capture_state_success(self, mock_file, mock_run, mock_which):
        """Test successful state capture."""
        # Mock file reads
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",  # /etc/passwd
            "root:x:0:",  # /etc/group
        ]

        # Mock command execution
        mock_which.side_effect = lambda cmd: cmd in ["dpkg", "ufw"]
        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
            Mock(stdout="Status: inactive", returncode=0),  # ufw
            Mock(stdout="", returncode=0),  # dpkg
        ]

        snapshot = capture_state(allowlist_paths=[], timeout_per_cmd=5)

        assert isinstance(snapshot, ConcreteSnapshot)
        assert "root" in snapshot.users_passwd
        assert snapshot.systemctl_output == "[]"

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_capture_state_with_paths(self, mock_file, mock_run, mock_which):
        """Test capture with allowlist paths."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        mock_which.side_effect = lambda cmd: cmd in ["dpkg", "ufw"]

        # Mock Path.exists() to return True
        test_path = Path("/etc/nginx/nginx.conf")

        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
            Mock(stdout="", returncode=0),  # ufw
            Mock(
                stdout="/etc/nginx/nginx.conf 644 root root 1024", returncode=0
            ),  # stat
            Mock(stdout="", returncode=0),  # dpkg
        ]

        with patch.object(Path, "exists", return_value=True):
            snapshot = capture_state(allowlist_paths=[test_path], timeout_per_cmd=5)

        assert str(test_path) in snapshot.file_stats

    @patch("builtins.open")
    def test_capture_state_permission_denied(self, mock_file):
        """Test handling permission denied."""
        mock_file.side_effect = PermissionError("Access denied")

        with pytest.raises(SnapshotPermissionError, match="Cannot read /etc/passwd"):
            capture_state(allowlist_paths=[], timeout_per_cmd=5)

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_capture_state_timeout(self, mock_file, mock_run, mock_which):
        """Test handling command timeout."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        mock_which.side_effect = lambda cmd: cmd in ["dpkg", "ufw"]

        # Mock timeout on systemctl (raise SnapshotTimeoutError directly since we're mocking _run_command)
        mock_run.side_effect = SnapshotTimeoutError("Command timed out after 5s")

        with pytest.raises(SnapshotTimeoutError, match="Command timed out"):
            capture_state(allowlist_paths=[], timeout_per_cmd=5)

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_platform_detection_rpm(self, mock_file, mock_run, mock_which):
        """Test RPM-based system detection."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        # Only rpm available
        mock_which.side_effect = lambda cmd: cmd == "rpm"

        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
            Mock(stdout="", returncode=0),  # rpm
        ]

        snapshot = capture_state(allowlist_paths=[], timeout_per_cmd=5)

        # Should use rpm instead of dpkg
        assert isinstance(snapshot, ConcreteSnapshot)

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_platform_detection_no_firewall(self, mock_file, mock_run, mock_which):
        """Test system with no firewall tool."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        # No firewall tool available
        mock_which.side_effect = lambda cmd: cmd == "dpkg"

        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
            Mock(stdout="", returncode=0),  # dpkg
        ]

        snapshot = capture_state(allowlist_paths=[], timeout_per_cmd=5)

        # Should have empty ufw_status
        assert snapshot.ufw_status == ""

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_platform_detection_iptables(self, mock_file, mock_run, mock_which):
        """Test iptables-based system detection."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        # Only iptables available (no ufw, no rpm)
        mock_which.side_effect = lambda cmd: cmd == "iptables"

        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
            Mock(stdout="Chain INPUT", returncode=0),  # iptables
        ]

        snapshot = capture_state(allowlist_paths=[], timeout_per_cmd=5)

        # Should use iptables output
        assert "Chain INPUT" in snapshot.ufw_status

    @patch("builtins.open")
    def test_capture_state_read_group_error(self, mock_file):
        """Test handling error reading /etc/group."""
        mock_file.side_effect = [
            mock_open(read_data="root:x:0:0::/root:/bin/bash")(),
            Exception("Disk error"),
        ]

        with pytest.raises(SnapshotError, match="Failed to read /etc/group"):
            capture_state(allowlist_paths=[], timeout_per_cmd=5)

    @patch("bbmc.io.snapshot.shutil.which")
    @patch("bbmc.io.snapshot._run_command")
    @patch("builtins.open", new_callable=mock_open)
    def test_platform_detection_no_package_manager(
        self, mock_file, mock_run, mock_which
    ):
        """Test system with no package manager."""
        mock_file.return_value.read.side_effect = [
            "root:x:0:0::/root:/bin/bash",
            "root:x:0:",
        ]
        # No package manager available
        mock_which.side_effect = lambda cmd: False

        mock_run.side_effect = [
            Mock(stdout="[]", returncode=0),  # systemctl
        ]

        snapshot = capture_state(allowlist_paths=[], timeout_per_cmd=5)

        # Should have empty packages string
        assert snapshot.packages == ""


class TestParseSnapshot:
    """Tests for parse_snapshot function."""

    def test_parse_snapshot_valid(self):
        """Test parsing a complete valid snapshot."""
        snapshot = ConcreteSnapshot(
            users_passwd="root:x:0:0::/root:/bin/bash\nalice:x:1001:1001::/home/alice:/bin/bash",
            users_group="root:x:0:\nsudo:x:27:alice",
            systemctl_output='[{"unit": "nginx.service", "active": "active", "sub": "running"}]',
            ufw_status="[ 1] 22/tcp                     ALLOW IN    Anywhere",
            file_stats={
                "/etc/nginx/nginx.conf": "/etc/nginx/nginx.conf 644 root root 1024"
            },
            packages="ii  nginx          1.18.0       amd64        web server",
        )

        state = parse_snapshot(snapshot)

        assert isinstance(state, AbstractState)
        assert "root" in state.users
        assert "alice" in state.users
        assert state.users["alice"].is_sudoer is True
        assert "nginx.service" in state.services
        assert 22 in state.open_ports

    def test_parse_snapshot_empty(self):
        """Test parsing an empty snapshot."""
        snapshot = ConcreteSnapshot(
            users_passwd="",
            users_group="",
            systemctl_output="[]",
            ufw_status="",
            file_stats={},
            packages="",
        )

        state = parse_snapshot(snapshot)

        assert isinstance(state, AbstractState)
        assert len(state.users) == 0
        assert len(state.services) == 0

    def test_parse_snapshot_rpm_format(self):
        """Test parsing snapshot with RPM packages."""
        snapshot = ConcreteSnapshot(
            users_passwd="root:x:0:0::/root:/bin/bash",
            users_group="root:x:0:",
            systemctl_output="[]",
            ufw_status="",
            file_stats={},
            packages="nginx-1.18.0-1.el8.x86_64\nkernel-5.4.0-42.el8.x86_64",
        )

        state = parse_snapshot(snapshot)

        assert isinstance(state, AbstractState)
        assert "nginx" in state.packages

    def test_parse_snapshot_malformed(self):
        """Test parsing malformed snapshot."""
        snapshot = ConcreteSnapshot(
            users_passwd="root:x:0:0::/root:/bin/bash",
            users_group="root:x:0:",
            systemctl_output="{invalid json}",  # Malformed JSON
            ufw_status="",
            file_stats={},
            packages="",
        )

        with pytest.raises(ValueError, match="Failed to parse snapshot"):
            parse_snapshot(snapshot)


class TestRunCommand:
    """Tests for _run_command helper."""

    @patch("bbmc.io.snapshot.subprocess.run")
    def test_run_command_success(self, mock_run):
        """Test successful command execution."""
        mock_run.return_value = Mock(stdout="output", stderr="", returncode=0)

        from bbmc.io.snapshot import _run_command

        result = _run_command(["echo", "test"], timeout=5)

        assert result.stdout == "output"
        mock_run.assert_called_once()

    @patch("bbmc.io.snapshot.subprocess.run")
    def test_run_command_timeout(self, mock_run):
        """Test command timeout."""
        mock_run.side_effect = subprocess.TimeoutExpired("cmd", 5)

        from bbmc.io.snapshot import _run_command

        with pytest.raises(SnapshotTimeoutError):
            _run_command(["sleep", "10"], timeout=5)

    @patch("bbmc.io.snapshot.subprocess.run")
    def test_run_command_permission_error(self, mock_run):
        """Test command permission error."""
        mock_run.side_effect = PermissionError("Access denied")

        from bbmc.io.snapshot import _run_command

        with pytest.raises(SnapshotPermissionError):
            _run_command(["restricted"], timeout=5)

    @patch("bbmc.io.snapshot.subprocess.run")
    def test_run_command_failed(self, mock_run):
        """Test failed command execution."""
        mock_run.side_effect = subprocess.CalledProcessError(1, "cmd", stderr="error")

        from bbmc.io.snapshot import _run_command

        with pytest.raises(SnapshotError, match="Command failed"):
            _run_command(["false"], timeout=5)
