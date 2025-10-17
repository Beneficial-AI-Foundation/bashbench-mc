# BashBench Usage Guide

## Overview

**BashBench** is a comprehensive benchmark corpus of 257 Bash/shell scripting tasks designed for evaluating code generation capabilities. This project uses BashBench to ground sysadmin automation in concrete, verifiable tasks—specifically those that map to our model-checked abstract state space.

## Dataset Structure

**Location:** `./data/bashbench.json`

**Top-level keys:**
- `train`: 100 tasks
- `test`: 157 tasks

**Task schema:**
```json
{
  "task_id": 511704,
  "task_description": "Task: Create a Bash Script for File Generation...",
  "task_verifiable": "import pytest\n...",
  "private_tests": "import pytest\n..."
}
```

**Fields:**
- **task_id** (int): Unique identifier
- **task_description** (str): Natural language task specification, including requirements, error handling, examples
- **task_verifiable** (str): Public pytest test suite (visible to agents during training)
- **private_tests** (str): Comprehensive pytest test suite (evaluation only)

## Task Categories (Relevant to This Project)

BashBench spans a wide range of shell scripting tasks. For this project's **sysadmin + model checking** scope, tasks fall into these categories:

### 1. **In-Scope: Core Sysadmin Operations**

These tasks directly map to our abstract state atoms and can be model-checked:

- **User/Group Management**
  - Example tasks: user creation, group assignment, sudoers manipulation
  - Maps to: `count_sudoers`, `user_in_group(u,g)`

- **Service Management**
  - Example: Task 574105 ("System Service Management Script Implementation")
  - Maps to: `running(service)`, `deployed(service)`
  - Commands: `systemctl start/stop/restart`, process checks via `ps`

- **Firewall/Network Rules**
  - Example: Tasks mentioning SSH configuration, port management
  - Maps to: `open(port)`, `approved(port)`
  - Commands: `ufw allow/deny`, `iptables`

- **File Permissions & Ownership**
  - Common across many tasks (e.g., Task 511704: "Set directory permissions to 755")
  - Maps to: `mode(file)`, `owner(file,user)`, `can_write(user,path)`
  - Commands: `chmod`, `chown`, `chgrp`

- **Package Management** (less common in BashBench, but addressable)
  - Maps to: `installed(package)`
  - Commands: `apt`, `apk`, `yum`

### 2. **Peripheral: Useful for Testing/Validation**

Tasks that don't directly model sysadmin state but are useful for integration:

- **File I/O & Logging**
  - Example: Task 574105 requires `/var/log/service-toggle.log`
  - Useful for: Audit trails, compensating actions, monitoring

- **Text Processing**
  - Example: Task 76105 (text file processing with `nano`)
  - Useful for: Config file manipulation (e.g., editing `/etc/ssh/sshd_config`)

- **Data Validation & Parsing**
  - Example: Task 26576 (gene ID management with TSV files)
  - Useful for: Parsing `/etc/passwd`, `/etc/group`, system state files

### 3. **Out-of-Scope: Non-Sysadmin Tasks**

These are valid BashBench tasks but do NOT align with our model-checking goals:

- Pure text/data processing with no system state impact
- Application-specific logic (e.g., gene databases, address books)
- Complex string manipulation without sysadmin context

**Policy:** Flag these as `UNMODELED` and skip during task selection.

---

## How to Use BashBench in This Project

### A. Task Selection & Mapping

**1. Query relevant tasks**

Use `jq` to filter tasks by keywords:

```bash
# Find all service management tasks
jq -r '.train[] | select(.task_description | test("service|systemctl|daemon"; "i")) | {task_id, title: (.task_description | split("\n")[0])}' data/bashbench.json

# Find all user/group tasks
jq -r '.train[] | select(.task_description | test("user|group|sudo"; "i")) | .task_id' data/bashbench.json
```

**2. Create a mapping file: `bashbench_map.json`**

For each selected task, define:

```json
{
  "574105": {
    "title": "System Service Management Script Implementation",
    "category": "service_management",
    "atoms": ["running(sshd)", "deployed(sshd)"],
    "commands": ["systemctl", "ps"],
    "properties": [
      "G deployed(sshd) -> F running(sshd)",
      "G (toggle_count % 2 == 0) -> running(sshd) == initial_state"
    ],
    "plan_template": {
      "intent": "Toggle SSH service state",
      "steps": [
        {"cmd": "systemctl", "args": {"action": "start|stop", "service": "sshd"}},
        {"cmd": "append_log", "args": {"path": "/var/log/service-toggle.log"}}
      ]
    }
  }
}
```

**3. Generate test harnesses**

The pytest tests in `task_verifiable` and `private_tests` can be adapted to:
- Validate the DSL plan before execution
- Verify postconditions after model checking
- Serve as runtime monitors (property checkers)

### B. Verification Workflow Integration

**Input:** BashBench task ID + current abstract state

**Process:**

1. **Lookup task in `bashbench_map.json`**
   - Retrieve atoms, properties, command templates

2. **Synthesize Plan DSL (YAML)**
   - Use task requirements to fill `plan` section
   - Infer `compensate` steps from task description

3. **Compile to TLA+ model**
   - Map atoms → TLA+ state variables
   - Map commands → TLA+ actions
   - Encode properties as temporal formulas

4. **Run Apalache**
   ```bash
   docker run --rm -v $(pwd):/var/apalache ghcr.io/apalache-mc/apalache check TaskModel.tla
   ```

5. **Interpret results**
   - **PASS** → Submit plan for human approval
   - **FAIL** → Extract counterexample trace, refine plan

6. **Execute (if approved)**
   - Run `solution.sh` via sealed executor
   - Monitor using adapted pytest checks

7. **Validate postconditions**
   - Compare actual state vs. predicted state
   - Run `task_verifiable` tests

### C. Property Derivation from BashBench Tests

Many BashBench tests embed **implicit properties** that can be formalized:

**Example: Task 574105**

```python
# From task_verifiable:
def test_toggle_functionality():
    initial_status = subprocess.run(['./service-status.sh'], ...).stdout.strip()
    subprocess.run(['./toggle-service.sh'], check=True)
    new_status = subprocess.run(['./service-status.sh'], ...).stdout.strip()
    assert initial_status != new_status
```

**Derived property (CTL):**

```
AG (toggle_executed -> AX (running != running'))
```

Translation: "After every toggle, the service state must change in the next step."

### D. Creating New Tasks from BashBench Templates

If a BashBench task is **close** to in-scope but needs adaptation:

1. Copy the `task_description` and modify to:
   - Remove out-of-scope operations (e.g., replace gene databases with user lists)
   - Add explicit atomicity/safety constraints
   - Reference the property library (§4 of CLAUDE.md)

2. Adapt tests to use the DSL executor instead of raw `./solution.sh`

3. Add to `bashbench_map.json` with a new synthetic task ID

---

## Example Walkthrough: Task 574105

**Task:** "System Service Management Script Implementation"

**Mapping:**

```json
{
  "task_id": 574105,
  "atoms": ["running(sshd)"],
  "properties": [
    "G count_sudoers >= 1",  // Don't lock out admin while SSH is down
    "G deployed(sshd) -> F running(sshd)"
  ],
  "commands": ["systemctl", "ps"]
}
```

**Plan DSL (YAML):**

```yaml
version: 1
intent: "Toggle SSH service state"
world_assumptions:
  - "Current SSH state is known via ps"
plan:
  - cmd: systemctl
    args: { action: "stop", service: "sshd" }
    compensate: { cmd: systemctl, args: { action: "start", service: "sshd" } }
  - cmd: append_log
    args: { path: "/var/log/service-toggle.log", message: "SSH toggled" }
```

**TLA+ Snippet (conceptual):**

```tla
VARIABLES sshd_running, sudoers_count

ToggleSSH ==
  /\ sudoers_count >= 1  \* Safety: don't lock out admin
  /\ sshd_running' = ~sshd_running
  /\ UNCHANGED sudoers_count

SafetyInvariant == sudoers_count >= 1
LivenessProperty == <>(sshd_running)
```

**Verification:**

```bash
apalache check --inv=SafetyInvariant TaskSSH.tla
```

**Postcondition Check (from pytest):**

```python
# Verify toggle worked
final_status = subprocess.run(['./service-status.sh'], ...).stdout.strip()
assert final_status == "Service is stopped"

# Verify log exists
assert os.path.exists('/var/log/service-toggle.log')
```

---

## Recommendations for Agents

1. **Start with simple tasks:** Service toggling, user creation, file permissions
2. **Use property templates:** Don't invent new atoms; extend the library in §4 of CLAUDE.md
3. **Leverage tests:** BashBench tests are gold—adapt them for monitors and postcondition checks
4. **Iterate on mappings:** `bashbench_map.json` is a living artifact; refine as you discover edge cases
5. **Flag ambiguities:** If a task's safety requirements are unclear, request human clarification

---

## Statistics

- **Total tasks:** 257 (100 train, 157 test)
- **Estimated in-scope tasks:** ~30-40 (service management, user/group ops, permissions, firewall rules)
- **High-value exemplars:**
  - Task 574105: Service management
  - Task 511704: Permissions & directory ops
  - Tasks mentioning `ssh`, `systemctl`, `ufw`, `chmod`, `user`, `sudo`

---

## References

- Original BashBench paper: Bhatt et al.
- Benchmark data: `./data/bashbench.json`
- Project instructions: `./CLAUDE.md`
- Apalache docs: https://apalache-mc.org/docs/apalache/installation/docker.html
