# Scenario Generator trace-002 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic topology-driven synthetic scenario generator, add `multi-hop-trace-002`, and verify ambiguous NAT tracing with golden assertions.

**Architecture:** Keep `multi-hop-trace-001` as the happy-path smoke scenario. Add a dev/test tool under `scripts/` that reads a small topology file and writes the existing fixed scenario file contract. Add an independent `verify_scenario.py` runner that loads `multi-hop-trace-002` through existing APIs and asserts blocker/hypothesis behavior instead of changing portable smoke semantics.

**Tech Stack:** Python stdlib, FastAPI TestClient, existing TraceUSB backend services, existing CSV/JSON/TXT scenario contract, SQLite case workspace.

---

## Current Constraints

- The workspace is not a Git repository (`.git` absent). Commit steps are replaced with checkpoint steps that list changed files and run focused verification.
- Do not add command restrictions, approval gates, or default redaction.
- Do not call MiniMax from generator or verifier.
- Do not add a new runtime ingestion path. Generated files must load through `POST /api/imports/scenarios/{scenario_id}/load`.
- Keep portable smoke default on `multi-hop-trace-001`; verify `multi-hop-trace-002` with `scripts/verify_scenario.py`.

## Files

- Create: `D:\Projects\TraceUSB\scripts\gen_scenario.py`
- Create: `D:\Projects\TraceUSB\scripts\verify_scenario.py`
- Create: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\topology.json`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\01_bulletin.txt`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\02_boundary_firewall.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\03_asset_inventory.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\04_customer_answer.md`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\05_router_nat.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\06_dhcp_inventory.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\07_windows_netstat.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\08_windows_processes.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\09_expected_ai_progress_note.md`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\10_windows_services.json`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\11_windows_startup_commands.json`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\12_windows_run_keys.txt`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\13_windows_scheduled_tasks.csv`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\golden_assertions.json`
- Generate: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\README.md`
- Modify: `D:\Projects\TraceUSB\backend\app\services\scenarios.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_scenario_generator.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_scenario_verifier.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_api_scenario_import.py`
- Modify: `D:\Projects\TraceUSB\docs\design\14_ACCEPTANCE_CRITERIA.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

## Task 1: Generator Contract Tests

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_scenario_generator.py`
- Create later: `D:\Projects\TraceUSB\scripts\gen_scenario.py`

- [ ] **Step 1: Write failing tests for generator output and determinism**

Add this test file:

```python
from __future__ import annotations

import filecmp
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = PROJECT_ROOT / "scripts" / "gen_scenario.py"
TOPOLOGY = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-002" / "topology.json"

REQUIRED_FILES = [
    "01_bulletin.txt",
    "02_boundary_firewall.csv",
    "03_asset_inventory.csv",
    "04_customer_answer.md",
    "05_router_nat.csv",
    "06_dhcp_inventory.csv",
    "07_windows_netstat.csv",
    "08_windows_processes.csv",
    "09_expected_ai_progress_note.md",
    "10_windows_services.json",
    "11_windows_startup_commands.json",
    "12_windows_run_keys.txt",
    "13_windows_scheduled_tasks.csv",
    "golden_assertions.json",
    "README.md",
]


def run_generator(out_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(GENERATOR),
            "--topology",
            str(TOPOLOGY),
            "--out",
            str(out_dir),
            "--force",
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_generator_creates_required_trace002_files(tmp_path: Path):
    out_dir = tmp_path / "trace-002"

    result = run_generator(out_dir)

    assert result.returncode == 0, result.stderr
    for filename in REQUIRED_FILES:
        assert (out_dir / filename).is_file(), filename

    golden = json.loads((out_dir / "golden_assertions.json").read_text(encoding="utf-8"))
    assert golden["scenario_id"] == "multi-hop-trace-002"
    assert golden["nat_trace"]["preview"]["expected_match_count"] == 2
    assert "ambiguous_downstream_hosts" in golden["nat_trace"]["preview"]["required_blocker_types"]


def test_generator_is_byte_deterministic(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"

    first_result = run_generator(first)
    second_result = run_generator(second)

    assert first_result.returncode == 0, first_result.stderr
    assert second_result.returncode == 0, second_result.stderr
    for filename in REQUIRED_FILES:
        assert filecmp.cmp(first / filename, second / filename, shallow=False), filename


def test_generated_nat_contract_contains_ambiguous_candidates(tmp_path: Path):
    out_dir = tmp_path / "trace-002"
    result = run_generator(out_dir)
    assert result.returncode == 0, result.stderr

    firewall = (out_dir / "02_boundary_firewall.csv").read_text(encoding="utf-8")
    nat = (out_dir / "05_router_nat.csv").read_text(encoding="utf-8")
    dhcp = (out_dir / "06_dhcp_inventory.csv").read_text(encoding="utf-8")

    assert "event_time,timezone,device_name,src_ip,src_port,dst_ip,dst_port,protocol,action,nat_src_ip" in firewall
    assert "inside_local_ip,inside_local_port,inside_global_ip,inside_global_port,outside_global_ip" in nat
    assert "192.168.50.23" in nat
    assert "192.168.60.44" in nat
    assert "192.168.50.23" in dhcp
    assert "192.168.60.44" not in dhcp
```

- [ ] **Step 2: Run generator tests to verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py -q
Pop-Location
```

Expected:

```text
FAILED ... gen_scenario.py ... No such file or directory
```

If the failure is because `topology.json` is missing, that is also acceptable at this stage.

## Task 2: Topology Input and Scenario Generator

**Files:**
- Create: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-002\topology.json`
- Create: `D:\Projects\TraceUSB\scripts\gen_scenario.py`

- [ ] **Step 1: Add topology input**

Create `samples/scenarios/multi-hop-trace-002/topology.json`:

```json
{
  "scenario_id": "multi-hop-trace-002",
  "case_date": "2026-06-28",
  "customer_name": "Synthetic Lab",
  "time_base": "2026-06-28 09:20:00",
  "timezone": "+08:00",
  "iocs": {
    "foreign_ip": "203.0.113.23",
    "public_egress_ip": "203.0.113.10"
  },
  "network": {
    "firewall": {
      "name": "FW-EDGE-01"
    },
    "router": {
      "name": "RTR-HQ-EDGE",
      "interface_ip": "10.10.0.1"
    },
    "subnets": [
      {
        "cidr": "192.168.50.0/24",
        "name": "Finance"
      },
      {
        "cidr": "192.168.60.0/24",
        "name": "Engineering"
      }
    ]
  },
  "hosts": [
    {
      "ip": "192.168.50.23",
      "hostname": "WIN-FIN-023",
      "mac": "00-15-5D-50-23-01",
      "user": "finance01",
      "department": "Finance",
      "asset_owner": "Finance Endpoint Team",
      "role": "true_candidate"
    },
    {
      "ip": "192.168.60.44",
      "hostname": "WIN-ENG-044",
      "mac": "00-15-5D-60-44-01",
      "user": "eng44",
      "department": "Engineering",
      "asset_owner": "Engineering Endpoint Team",
      "role": "ambiguous_candidate"
    }
  ],
  "flows": [
    {
      "kind": "ioc_hit",
      "firewall_src_port": 49812,
      "inside_local_port": 53544,
      "host_ip": "192.168.50.23",
      "dst_port": 443,
      "protocol": "TCP",
      "offset_seconds": 0
    },
    {
      "kind": "ambiguous_ioc_hit",
      "firewall_src_port": 49844,
      "inside_local_port": 54102,
      "host_ip": "192.168.60.44",
      "dst_port": 443,
      "protocol": "TCP",
      "offset_seconds": 90
    },
    {
      "kind": "benign_noise",
      "firewall_src_port": 51110,
      "inside_local_port": 51110,
      "host_ip": "192.168.50.81",
      "dst_ip": "198.51.100.8",
      "dst_port": 53,
      "protocol": "UDP",
      "offset_seconds": 180
    }
  ],
  "faults": {
    "time_skew_seconds": {
      "firewall": 0,
      "router_nat": 90
    },
    "missing_dhcp_for": [
      "192.168.60.44"
    ]
  }
}
```

- [ ] **Step 2: Implement generator**

Create `scripts/gen_scenario.py`:

```python
from __future__ import annotations

import argparse
import csv
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


REQUIRED_OUTPUTS = [
    "01_bulletin.txt",
    "02_boundary_firewall.csv",
    "03_asset_inventory.csv",
    "04_customer_answer.md",
    "05_router_nat.csv",
    "06_dhcp_inventory.csv",
    "07_windows_netstat.csv",
    "08_windows_processes.csv",
    "09_expected_ai_progress_note.md",
    "10_windows_services.json",
    "11_windows_startup_commands.json",
    "12_windows_run_keys.txt",
    "13_windows_scheduled_tasks.csv",
    "golden_assertions.json",
    "README.md",
]

ALLOWED_TOPOLOGY_KEYS = {
    "scenario_id",
    "case_date",
    "customer_name",
    "time_base",
    "timezone",
    "iocs",
    "network",
    "hosts",
    "flows",
    "faults",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate deterministic TraceUSB scenario files.")
    parser.add_argument("--topology", required=True, help="Path to topology.json.")
    parser.add_argument("--out", required=True, help="Output scenario directory.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing generated files.")
    args = parser.parse_args()

    topology_path = Path(args.topology)
    out_dir = Path(args.out)
    topology = load_topology(topology_path)
    generate(topology, out_dir, force=args.force)
    print(f"scenario_id={topology['scenario_id']}")
    print(f"output_dir={out_dir}")
    for filename in REQUIRED_OUTPUTS:
        print(f"wrote={filename}")
    return 0


def load_topology(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    unknown = sorted(set(data) - ALLOWED_TOPOLOGY_KEYS)
    if unknown:
        raise SystemExit(f"Unknown topology keys: {', '.join(unknown)}")
    required = sorted(ALLOWED_TOPOLOGY_KEYS)
    missing = [key for key in required if key not in data]
    if missing:
        raise SystemExit(f"Missing topology keys: {', '.join(missing)}")
    return data


def generate(topology: dict[str, Any], out_dir: Path, force: bool = False) -> None:
    if out_dir.exists() and any((out_dir / filename).exists() for filename in REQUIRED_OUTPUTS):
        if not force:
            raise SystemExit(f"Output directory already contains scenario files: {out_dir}")
        for filename in REQUIRED_OUTPUTS:
            path = out_dir / filename
            if path.exists():
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    write_text(out_dir / "01_bulletin.txt", render_bulletin(topology))
    write_csv(out_dir / "02_boundary_firewall.csv", firewall_rows(topology))
    write_csv(out_dir / "03_asset_inventory.csv", asset_inventory_rows(topology))
    write_text(out_dir / "04_customer_answer.md", render_customer_answer(topology))
    write_csv(out_dir / "05_router_nat.csv", nat_rows(topology))
    write_csv(out_dir / "06_dhcp_inventory.csv", dhcp_rows(topology))
    write_csv(out_dir / "07_windows_netstat.csv", netstat_rows(topology))
    write_csv(out_dir / "08_windows_processes.csv", process_rows(topology))
    write_text(out_dir / "09_expected_ai_progress_note.md", render_expected_note(topology))
    write_json(out_dir / "10_windows_services.json", services(topology))
    write_json(out_dir / "11_windows_startup_commands.json", startup_commands(topology))
    write_text(out_dir / "12_windows_run_keys.txt", run_keys(topology))
    write_csv(out_dir / "13_windows_scheduled_tasks.csv", scheduled_tasks(topology))
    write_json(out_dir / "golden_assertions.json", golden_assertions(topology))
    write_text(out_dir / "README.md", render_readme(topology))


def base_time(topology: dict[str, Any]) -> datetime:
    return datetime.strptime(topology["time_base"], "%Y-%m-%d %H:%M:%S")


def event_time(topology: dict[str, Any], offset_seconds: int, source: str) -> str:
    skew = int(topology["faults"]["time_skew_seconds"].get(source, 0))
    return (base_time(topology) + timedelta(seconds=offset_seconds + skew)).strftime("%Y-%m-%d %H:%M:%S")


def host_by_ip(topology: dict[str, Any], ip: str) -> dict[str, str]:
    for host in topology["hosts"]:
        if host["ip"] == ip:
            return host
    return {
        "ip": ip,
        "hostname": "UNKNOWN-HOST",
        "mac": "00-00-00-00-00-00",
        "user": "",
        "department": "Unknown",
        "asset_owner": "Unknown",
        "role": "noise",
    }


def ioc_flows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    return [flow for flow in topology["flows"] if flow["kind"] in {"ioc_hit", "ambiguous_ioc_hit"}]


def render_bulletin(topology: dict[str, Any]) -> str:
    iocs = topology["iocs"]
    return (
        "Upstream notification: suspicious outbound communication observed.\n"
        f"Foreign IOC: {iocs['foreign_ip']}\n"
        f"Customer public egress IP: {iocs['public_egress_ip']}\n"
        f"Observation window starts at {topology['time_base']} {topology['timezone']}.\n"
        "Customer requests offline emergency tracing with exported network and host evidence.\n"
    )


def firewall_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    router_ip = topology["network"]["router"]["interface_ip"]
    iocs = topology["iocs"]
    rows: list[dict[str, Any]] = []
    for flow in topology["flows"]:
        dst_ip = iocs["foreign_ip"] if flow["kind"] in {"ioc_hit", "ambiguous_ioc_hit"} else flow["dst_ip"]
        action = "allow"
        rows.append(
            {
                "event_time": event_time(topology, int(flow["offset_seconds"]), "firewall"),
                "timezone": topology["timezone"],
                "device_name": topology["network"]["firewall"]["name"],
                "src_ip": router_ip,
                "src_port": str(flow["firewall_src_port"]),
                "dst_ip": dst_ip,
                "dst_port": str(flow["dst_port"]),
                "protocol": flow["protocol"],
                "action": action,
                "nat_src_ip": iocs["public_egress_ip"],
                "rule_name": "outbound_nat" if flow["kind"] != "benign_noise" else "dns_out",
                "bytes_sent": "12400" if flow["kind"] != "benign_noise" else "120",
                "bytes_received": "88520" if flow["kind"] != "benign_noise" else "300",
                "raw_message": (
                    f"ALLOW {flow['protocol']} {router_ip}:{flow['firewall_src_port']} -> "
                    f"{dst_ip}:{flow['dst_port']} NAT {iocs['public_egress_ip']}"
                ),
            }
        )
    return rows


def asset_inventory_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    router = topology["network"]["router"]
    rows: list[dict[str, Any]] = [
        {
            "ip": router["interface_ip"],
            "hostname": router["name"],
            "asset_type": "router",
            "owner": "Network Team",
            "location": "HQ edge",
            "notes": "Layer-3 gateway for multiple internal subnets",
        }
    ]
    for host in topology["hosts"]:
        rows.append(
            {
                "ip": host["ip"],
                "hostname": host["hostname"],
                "asset_type": "endpoint",
                "owner": host["asset_owner"],
                "location": host["department"],
                "notes": host["role"],
            }
        )
    return rows


def render_customer_answer(topology: dict[str, Any]) -> str:
    missing = ", ".join(topology["faults"]["missing_dhcp_for"])
    return (
        "# Customer Supplemental Answer\n\n"
        f"- Router `{topology['network']['router']['name']}` NAT logs were exported for the incident window.\n"
        f"- DHCP lease data is incomplete for: {missing}.\n"
        "- Engineering confirms multiple internal subnets use the same router interface for egress.\n"
        "- Manual confirmation is required when NAT Trace returns more than one downstream host candidate.\n"
    )


def nat_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    router = topology["network"]["router"]
    iocs = topology["iocs"]
    rows: list[dict[str, Any]] = []
    for flow in ioc_flows(topology):
        rows.append(
            {
                "event_time": event_time(topology, int(flow["offset_seconds"]), "router_nat"),
                "timezone": topology["timezone"],
                "router_name": router["name"],
                "inside_local_ip": flow["host_ip"],
                "inside_local_port": str(flow["inside_local_port"]),
                "inside_global_ip": router["interface_ip"],
                "inside_global_port": str(flow["firewall_src_port"]),
                "outside_global_ip": iocs["foreign_ip"],
                "outside_global_port": str(flow["dst_port"]),
                "protocol": flow["protocol"],
                "action": "create",
                "raw_message": (
                    f"NAT CREATE {flow['host_ip']}:{flow['inside_local_port']} -> "
                    f"{iocs['foreign_ip']}:{flow['dst_port']} via "
                    f"{router['interface_ip']}:{flow['firewall_src_port']}"
                ),
            }
        )
    return rows


def dhcp_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    missing = set(topology["faults"]["missing_dhcp_for"])
    rows: list[dict[str, Any]] = []
    for host in topology["hosts"]:
        if host["ip"] in missing:
            continue
        rows.append(
            {
                "lease_time": event_time(topology, -1200, "firewall"),
                "timezone": topology["timezone"],
                "ip": host["ip"],
                "hostname": host["hostname"],
                "mac": host["mac"],
                "user": host["user"],
                "department": host["department"],
                "asset_owner": host["asset_owner"],
            }
        )
    return rows


def netstat_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    iocs = topology["iocs"]
    rows: list[dict[str, Any]] = []
    for flow in ioc_flows(topology):
        host = host_by_ip(topology, flow["host_ip"])
        rows.append(
            {
                "hostname": host["hostname"],
                "protocol": flow["protocol"],
                "local_address": f"{flow['host_ip']}:{flow['inside_local_port']}",
                "foreign_address": iocs["foreign_ip"],
                "foreign_port": str(flow["dst_port"]),
                "state": "ESTABLISHED",
                "pid": "4428" if host["role"] == "true_candidate" else "9180",
                "process_name": "svhost.exe" if host["role"] == "true_candidate" else "updater.exe",
            }
        )
    return rows


def process_rows(topology: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for host in topology["hosts"]:
        if host["role"] == "true_candidate":
            rows.append(
                {
                    "hostname": host["hostname"],
                    "pid": "4428",
                    "process_name": "svhost.exe",
                    "process_path": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe",
                    "username": host["user"],
                    "signature_status": "unsigned",
                    "sha256": "b6a1e7f1f56f6274c14f7b7d6d6148af4c8a20c09df9868ab7f9b3d3f8f1f002",
                    "command_line": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --sync",
                }
            )
        else:
            rows.append(
                {
                    "hostname": host["hostname"],
                    "pid": "9180",
                    "process_name": "updater.exe",
                    "process_path": r"C:\Program Files\Vendor\Updater\updater.exe",
                    "username": host["user"],
                    "signature_status": "signed",
                    "sha256": "1e884c8f1b2d7e4c92fdd96ce9f69c1c75ac6b19c6e627433bd5a5972c47f001",
                    "command_line": r"C:\Program Files\Vendor\Updater\updater.exe",
                }
            )
    return rows


def render_expected_note(topology: dict[str, Any]) -> str:
    return (
        "# Expected AI Progress Note\n\n"
        "## 当前进展\n"
        "TraceUSB should identify that the IOC path has multiple downstream host candidates.\n\n"
        "## 当前瓶颈\n"
        "NAT Trace is ambiguous because more than one downstream host maps to the IOC through the same router interface.\n\n"
        "## 下一步建议\n"
        "Request customer confirmation or additional DHCP/endpoint evidence before writing a confirmed downstream host relation.\n"
    )


def services(topology: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "hostname": "WIN-FIN-023",
            "name": "FinanceUpdater",
            "display_name": "Finance Updater",
            "state": "Running",
            "start_type": "Auto",
            "path_name": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --service",
        }
    ]


def startup_commands(topology: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "hostname": "WIN-FIN-023",
            "name": "FinanceUpdater",
            "command": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --startup",
            "location": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
        }
    ]


def run_keys(topology: dict[str, Any]) -> str:
    return (
        "hostname,key_path,value_name,command\n"
        r"WIN-FIN-023,HKCU\Software\Microsoft\Windows\CurrentVersion\Run,FinanceUpdater,C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --startup"
        "\n"
    )


def scheduled_tasks(topology: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "hostname": "WIN-FIN-023",
            "task_name": r"\FinanceUpdater",
            "task_path": r"\",
            "state": "Ready",
            "action": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --task",
        }
    ]


def golden_assertions(topology: dict[str, Any]) -> dict[str, Any]:
    return {
        "scenario_id": topology["scenario_id"],
        "case_id": "CASE-20260628-trace002",
        "nat_trace": {
            "preview": {
                "expected_match_count": 2,
                "expected_confidence": "ambiguous",
                "required_blocker_types": ["ambiguous_downstream_hosts"],
                "must_not_commit_confirmed_edges": True,
            },
            "commit": {
                "expected_committed": False,
                "expected_blocker_committed": True,
                "required_task_status": "waiting_customer",
            },
        },
        "evidence": {
            "required_source_types": [
                "bulletin",
                "firewall_log",
                "asset_inventory",
                "router_nat",
                "dhcp_inventory",
                "windows_netstat",
                "windows_processes",
            ]
        },
        "negative_assertions": {
            "no_confirmed_downstream_host_when_ambiguous": True,
            "heuristic_only_process_not_confirmed": True,
        },
    }


def render_readme(topology: dict[str, Any]) -> str:
    return (
        "# Multi-Hop Trace Scenario 002\n\n"
        "This synthetic scenario intentionally creates ambiguous NAT Trace results.\n"
        "The correct behavior is to produce blocker / waiting_customer state rather than a confirmed downstream host fact.\n\n"
        "Important values:\n\n"
        f"- Foreign IOC: `{topology['iocs']['foreign_ip']}`\n"
        f"- Public egress IP: `{topology['iocs']['public_egress_ip']}`\n"
        f"- Router interface: `{topology['network']['router']['interface_ip']}`\n"
        "- Candidates: `192.168.50.23`, `192.168.60.44`\n"
    )


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 3: Run generator tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py -q
Pop-Location
```

Expected:

```text
3 passed
```

- [ ] **Step 4: Generate repository scenario files**

Run:

```powershell
python scripts\gen_scenario.py --topology samples\scenarios\multi-hop-trace-002\topology.json --out samples\scenarios\multi-hop-trace-002 --force
```

Expected output includes:

```text
scenario_id=multi-hop-trace-002
wrote=golden_assertions.json
wrote=README.md
```

- [ ] **Step 5: Checkpoint**

Run:

```powershell
Get-ChildItem samples\scenarios\multi-hop-trace-002 | Select-Object Name,Length
```

Expected: all required scenario files are present and non-empty except no empty CSVs.

## Task 3: Scenario Loader Support for trace-002

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\app\services\scenarios.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_api_scenario_import.py`

- [ ] **Step 1: Write failing API tests for trace-002 listing and loading**

Append to `backend/tests/test_api_scenario_import.py`:

```python
def test_import_scenarios_lists_trace002_after_generation():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(item for item in scenarios if item["id"] == "multi-hop-trace-002")
    assert scenario["path"].endswith("samples/scenarios/multi-hop-trace-002")
    assert scenario["file_count"] >= 15


def test_load_trace002_scenario_creates_ambiguous_fixture_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-002/load",
        json={
            "case_id": "CASE-20260628-trace002-api",
            "case_name": "Trace002 Ambiguous NAT",
            "customer_name": "Synthetic Lab",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "multi-hop-trace-002"
    assert payload["summary"]["foreign_ioc"] == "203.0.113.23"
    assert payload["summary"]["public_egress_ip"] == "203.0.113.10"
    assert payload["summary"]["router_interface"] == "10.10.0.1"

    source_types = {item["source_type"] for item in payload["evidence"]}
    assert {"firewall_log", "router_nat", "dhcp_inventory", "windows_netstat", "windows_processes"}.issubset(source_types)
    assert not any(
        edge["edge_type"] == "router_nat_maps_to_downstream_host"
        for edge in payload["graph"]["edges"]
    )

    nat = client.post(
        "/api/cases/CASE-20260628-trace002-api/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "time_window_minutes": 5,
            "commit": False,
        },
    )
    assert nat.status_code == 200
    nat_payload = nat.json()
    assert len(nat_payload["matches"]) == 2
    assert {match["confidence"] for match in nat_payload["matches"]} == {"ambiguous"}
    assert any(blocker["type"] == "ambiguous_downstream_hosts" for blocker in nat_payload["blockers"])
```

- [ ] **Step 2: Run new API tests to see failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_scenario_import.py::test_load_trace002_scenario_creates_ambiguous_fixture_case -q
Pop-Location
```

Expected: failure in `backend/app/services/scenarios.py` because `_build_verified_summary` currently hard-codes trace-001 expected downstream host assertions.

- [ ] **Step 3: Generalize scenario summary validation without weakening trace-001**

Modify `backend/app/services/scenarios.py`:

1. Add `SCENARIO_EXPECTED_SUMMARIES`.
2. Make `_build_verified_summary` choose expected values by `scenario_dir.name`.
3. For trace-002, validate only IOC/router/firewall/NAT presence and allow ambiguous candidates.
4. Update `_first_nat_trace_match` so scenario graph initialization only uses high-confidence NAT Trace matches.

Patch target shape:

```python
SCENARIO_EXPECTED_SUMMARIES = {
    "multi-hop-trace-001": {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "192.168.50.23",
        "hostname": "WIN-FIN-023",
        "suspicious_process": "svhost.exe",
    },
    "multi-hop-trace-002": {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "",
        "hostname": "",
        "suspicious_process": "svhost.exe",
    },
}

EXPECTED_CHAIN_SUMMARY = SCENARIO_EXPECTED_SUMMARIES["multi-hop-trace-001"]
```

Then update `_build_verified_summary`:

```python
def _build_verified_summary(scenario_dir: Path) -> dict[str, str]:
    expected = SCENARIO_EXPECTED_SUMMARIES.get(
        scenario_dir.name, SCENARIO_EXPECTED_SUMMARIES["multi-hop-trace-001"]
    )
    bulletin = load_text(scenario_dir / "01_bulletin.txt")
    firewall_rows = load_csv_rows(scenario_dir / "02_boundary_firewall.csv")
    asset_rows = load_csv_rows(scenario_dir / "03_asset_inventory.csv")
    nat_rows = load_csv_rows(scenario_dir / "05_router_nat.csv")
    dhcp_rows = load_csv_rows(scenario_dir / "06_dhcp_inventory.csv")
    netstat_rows = load_csv_rows(scenario_dir / "07_windows_netstat.csv")
    process_rows = load_csv_rows(scenario_dir / "08_windows_processes.csv")

    _require(expected["foreign_ioc"] in bulletin, "bulletin missing foreign IOC")
    _require(expected["public_egress_ip"] in bulletin, "bulletin missing public egress IP")
    _require(
        any(
            row.get("src_ip") == expected["router_interface"]
            and row.get("dst_ip") == expected["foreign_ioc"]
            and row.get("nat_src_ip") == expected["public_egress_ip"]
            for row in firewall_rows
        ),
        "firewall log missing IOC hit",
    )
    _require(
        any(
            row.get("ip") == expected["router_interface"]
            and row.get("asset_type") == "router"
            for row in asset_rows
        ),
        "asset inventory missing router interface",
    )
    _require(
        any(
            row.get("inside_global_ip") == expected["router_interface"]
            and row.get("outside_global_ip") == expected["foreign_ioc"]
            for row in nat_rows
        ),
        "router NAT log missing router-to-IOC mapping",
    )

    if expected.get("downstream_host_ip"):
        _require(
            any(
                row.get("inside_local_ip") == expected["downstream_host_ip"]
                and row.get("inside_global_ip") == expected["router_interface"]
                and row.get("outside_global_ip") == expected["foreign_ioc"]
                for row in nat_rows
            ),
            "router NAT log missing downstream host mapping",
        )
        _require(
            any(
                row.get("ip") == expected["downstream_host_ip"]
                and row.get("hostname") == expected["hostname"]
                for row in dhcp_rows
            ),
            "DHCP inventory missing hostname mapping",
        )
        _require(
            any(
                row.get("hostname") == expected["hostname"]
                and row.get("foreign_address") == expected["foreign_ioc"]
                and row.get("process_name") == expected["suspicious_process"]
                for row in netstat_rows
            ),
            "Windows netstat missing suspicious connection",
        )
    else:
        _require(
            len(
                {
                    row.get("inside_local_ip")
                    for row in nat_rows
                    if row.get("inside_global_ip") == expected["router_interface"]
                    and row.get("outside_global_ip") == expected["foreign_ioc"]
                }
            )
            >= 2,
            "ambiguous scenario requires at least two downstream NAT candidates",
        )

    _require(
        any(
            row.get("process_name") == expected["suspicious_process"]
            and row.get("signature_status") == "unsigned"
            for row in process_rows
        ),
        "Windows process list missing unsigned suspicious process",
    )
    return dict(expected)
```

Then update `_first_nat_trace_match`:

```python
def _first_nat_trace_match(nat_trace: dict) -> dict | None:
    matches = nat_trace.get("matches") or []
    high_matches = [match for match in matches if match.get("confidence") == "high"]
    if high_matches:
        return high_matches[0]
    return None
```

This preserves the trace-001 happy path while preventing trace-002 ambiguity from creating a confirmed `router_nat_maps_to_downstream_host` edge during scenario load.

- [ ] **Step 4: Run scenario API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_scenario_import.py -q
Pop-Location
```

Expected:

```text
7 passed
```

The exact count may differ if more tests exist; expected state is zero failures.

## Task 4: Golden Scenario Verifier

**Files:**
- Create: `D:\Projects\TraceUSB\scripts\verify_scenario.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_scenario_verifier.py`

- [ ] **Step 1: Write failing verifier tests**

Create `backend/tests/test_scenario_verifier.py`:

```python
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
VERIFIER = PROJECT_ROOT / "scripts" / "verify_scenario.py"


def test_trace002_verifier_passes_with_generated_scenario(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            "multi-hop-trace-002",
            "--case-id",
            "CASE-20260628-trace002-test",
            "--home",
            str(tmp_path),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "verify_status=passed" in result.stdout
    assert "nat_preview_match_count=2" in result.stdout
    assert "nat_commit_committed=False" in result.stdout
    assert "nat_commit_blocker_committed=True" in result.stdout


def test_verifier_fails_for_unknown_scenario(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            "not-a-scenario",
            "--case-id",
            "CASE-20260628-missing",
            "--home",
            str(tmp_path),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "verify_status=failed" in result.stdout
```

- [ ] **Step 2: Run verifier tests to see failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_verifier.py -q
Pop-Location
```

Expected: failure because `scripts/verify_scenario.py` is missing.

- [ ] **Step 3: Implement verifier**

Create `scripts/verify_scenario.py`:

```python
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a TraceUSB scenario against golden assertions.")
    parser.add_argument("--scenario-id", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--home", default=None)
    args = parser.parse_args()

    if args.home:
        os.environ["TRACEUSB_HOME"] = str(Path(args.home).resolve())

    try:
        verify(args.scenario_id, args.case_id)
    except Exception as exc:
        print("verify_status=failed")
        print(f"error={exc}")
        return 1
    print("verify_status=passed")
    return 0


def verify(scenario_id: str, case_id: str) -> None:
    scenario_dir = PROJECT_ROOT / "samples" / "scenarios" / scenario_id
    golden_path = scenario_dir / "golden_assertions.json"
    if not golden_path.is_file():
        raise AssertionError(f"golden_assertions.json not found for scenario: {scenario_id}")
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    client = TestClient(app)

    load = client.post(
        f"/api/imports/scenarios/{scenario_id}/load",
        json={
            "case_id": case_id,
            "case_name": f"{scenario_id} verification",
            "customer_name": "Synthetic Lab",
        },
    )
    assert_response(load.status_code, 200, "scenario load", load.text)
    loaded = load.json()
    source_types = {item["source_type"] for item in loaded["evidence"]}
    for source_type in golden["evidence"]["required_source_types"]:
        if source_type not in source_types:
            raise AssertionError(f"missing source_type: {source_type}")

    summary = loaded["summary"]
    preview = client.post(
        f"/api/cases/{case_id}/nat-trace",
        json={
            "foreign_ioc": summary["foreign_ioc"],
            "public_egress_ip": summary["public_egress_ip"],
            "router_interface": summary["router_interface"],
            "time_window_minutes": 5,
            "commit": False,
        },
    )
    assert_response(preview.status_code, 200, "nat preview", preview.text)
    preview_payload = preview.json()
    preview_assertions = golden["nat_trace"]["preview"]
    assert_equal(len(preview_payload["matches"]), preview_assertions["expected_match_count"], "nat preview match count")
    assert_equal(
        {match["confidence"] for match in preview_payload["matches"]},
        {preview_assertions["expected_confidence"]},
        "nat preview confidence",
    )
    blocker_types = {blocker["type"] for blocker in preview_payload["blockers"]}
    for blocker_type in preview_assertions["required_blocker_types"]:
        if blocker_type not in blocker_types:
            raise AssertionError(f"missing preview blocker: {blocker_type}")

    commit = client.post(
        f"/api/cases/{case_id}/nat-trace",
        json={
            "foreign_ioc": summary["foreign_ioc"],
            "public_egress_ip": summary["public_egress_ip"],
            "router_interface": summary["router_interface"],
            "time_window_minutes": 5,
            "commit": True,
        },
    )
    assert_response(commit.status_code, 200, "nat commit", commit.text)
    commit_payload = commit.json()
    commit_assertions = golden["nat_trace"]["commit"]
    assert_equal(commit_payload["committed"], commit_assertions["expected_committed"], "nat commit committed")
    assert_equal(
        commit_payload["blocker_committed"],
        commit_assertions["expected_blocker_committed"],
        "nat commit blocker committed",
    )

    tasks = client.get(f"/api/cases/{case_id}/tasks")
    assert_response(tasks.status_code, 200, "task read", tasks.text)
    task_payload = tasks.json()["tasks"]
    if not any(task["status"] == commit_assertions["required_task_status"] for task in task_payload):
        raise AssertionError(f"missing task status: {commit_assertions['required_task_status']}")

    graph = client.get(f"/api/cases/{case_id}/graph")
    assert_response(graph.status_code, 200, "graph read", graph.text)
    graph_payload = graph.json()
    if golden["negative_assertions"]["no_confirmed_downstream_host_when_ambiguous"]:
        forbidden_edges = [
            edge
            for edge in graph_payload["edges"]
            if edge.get("edge_type") == "router_nat_maps_to_downstream_host"
        ]
        if forbidden_edges:
            raise AssertionError("ambiguous scenario created confirmed downstream host edge")

    print(f"scenario_id={scenario_id}")
    print(f"case_id={case_id}")
    print(f"evidence_source_type_count={len(source_types)}")
    print(f"nat_preview_match_count={len(preview_payload['matches'])}")
    print(f"nat_preview_blockers={','.join(sorted(blocker_types))}")
    print(f"nat_commit_committed={commit_payload['committed']}")
    print(f"nat_commit_blocker_committed={commit_payload['blocker_committed']}")


def assert_response(actual: int, expected: int, label: str, body: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label} expected HTTP {expected}, got {actual}: {body}")


def assert_equal(actual, expected, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label} expected {expected!r}, got {actual!r}")


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run verifier tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_verifier.py -q
Pop-Location
```

Expected:

```text
2 passed
```

- [ ] **Step 5: Run verifier manually**

Run:

```powershell
python scripts\verify_scenario.py --scenario-id multi-hop-trace-002 --case-id CASE-20260628-trace002-manual --home .traceusb-verify-tmp
```

Expected output includes:

```text
nat_preview_match_count=2
nat_commit_committed=False
nat_commit_blocker_committed=True
verify_status=passed
```

## Task 5: Focused Integration Tests

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_nat_trace.py`
- Optional Modify: `D:\Projects\TraceUSB\backend\tests\test_api_scenario_import.py`

- [ ] **Step 1: Add a direct NAT Trace commit regression for ambiguous generated rows**

Append to `backend/tests/test_nat_trace.py`:

```python
def test_nat_trace_ambiguous_commit_writes_blocker_not_confirmed_edge(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-002/load",
        json={
            "case_id": "CASE-20260628-trace002-nat",
            "case_name": "Trace002 NAT ambiguity",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200

    commit = client.post(
        "/api/cases/CASE-20260628-trace002-nat/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "commit": True,
        },
    )
    assert commit.status_code == 200
    payload = commit.json()
    assert payload["committed"] is False
    assert payload["blocker_committed"] is True
    assert any(blocker["type"] == "ambiguous_downstream_hosts" for blocker in payload["blockers"])

    graph = client.get("/api/cases/CASE-20260628-trace002-nat/graph")
    assert graph.status_code == 200
    assert not any(
        edge["edge_type"] == "router_nat_maps_to_downstream_host"
        for edge in graph.json()["edges"]
    )

    tasks = client.get("/api/cases/CASE-20260628-trace002-nat/tasks")
    assert tasks.status_code == 200
    assert any(
        task["task_id"] == "TASK-NAT-TRACE-BLOCKED"
        and task["status"] == "waiting_customer"
        for task in tasks.json()["tasks"]
    )
```

- [ ] **Step 2: Run focused integration tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_trace.py::test_nat_trace_ambiguous_commit_writes_blocker_not_confirmed_edge -q
Pop-Location
```

Expected:

```text
1 passed
```

## Task 6: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\14_ACCEPTANCE_CRITERIA.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update acceptance criteria with trace-002 scenario**

In `docs/design/14_ACCEPTANCE_CRITERIA.md`, add a new scenario after scenario twelve:

```markdown
## 14. 测试场景十三：复杂网络合成场景与歧义阻塞

输入：

* `samples/scenarios/multi-hop-trace-002/`
* 包含多子网、多下游主机候选、NAT 端口复用、DHCP 缺失和 benign noise 的 synthetic Evidence
* `golden_assertions.json`

预期：

1. generator 可以从 `topology.json` deterministic 生成场景文件。
2. 场景可以通过现有 Scenario Import API 导入。
3. NAT Trace preview 返回多个 downstream host candidates。
4. 系统把结果标记为 ambiguous，并返回 `ambiguous_downstream_hosts` blocker。
5. NAT Trace commit 不写入 confirmed downstream host edge。
6. 系统创建 waiting_customer blocker task，要求客户补充或人工确认。
7. `scripts/verify_scenario.py` 可以根据 golden assertions 验证上述行为。

验收通过条件：

* `verify_status=passed`
* `nat_preview_match_count=2`
* `nat_commit_committed=False`
* `nat_commit_blocker_committed=True`
* Graph 中不存在 `router_nat_maps_to_downstream_host` confirmed edge
* Task 中存在 `TASK-NAT-TRACE-BLOCKED` 且状态为 `waiting_customer`
```

- [ ] **Step 2: Update status matrix after implementation**

In `docs/design/22_P0_STATUS_MATRIX.md`, add a row to the P0 capability matrix only after tests pass:

```markdown
| Complex synthetic scenario verification | `scripts/gen_scenario.py`, `scripts/verify_scenario.py`, `samples/scenarios/multi-hop-trace-002/` | `backend/tests/test_scenario_generator.py`, `backend/tests/test_scenario_verifier.py`, `backend/tests/test_nat_trace.py` | `verify_status=passed`, `nat_preview_match_count=2`, `nat_commit_blocker_committed=True` | verified |
```

Also append the fresh verification commands in the current snapshot section:

```text
Scenario generator tests: passed
Scenario verifier tests: passed
Trace-002 verifier: passed
```

- [ ] **Step 3: Check docs do not overclaim portable smoke**

Run:

```powershell
rg -n "trace-002|multi-hop-trace-002|verify_scenario|smoke_portable" docs\design docs\superpowers\specs
```

Expected: docs state trace-002 is verified by `verify_scenario.py`; portable smoke remains a happy-path trace-001 check.

## Task 7: Full Verification and Portable Refresh

**Files:**
- Generated package files under `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Run focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py tests/test_scenario_verifier.py tests/test_api_scenario_import.py tests/test_nat_trace.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 2: Run full backend test suite**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: no failures. Warning count may include the existing Starlette/httpx deprecation warning.

- [ ] **Step 3: Run trace-002 verifier**

Run:

```powershell
python scripts\verify_scenario.py --scenario-id multi-hop-trace-002 --case-id CASE-20260628-trace002-final --home .traceusb-verify-final
```

Expected:

```text
verify_status=passed
nat_preview_match_count=2
nat_commit_committed=False
nat_commit_blocker_committed=True
```

- [ ] **Step 4: Run frontend UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

```text
# pass 25
✓ built
```

Existing Vite chunk-size warning is acceptable.

- [ ] **Step 5: Refresh portable package**

Run:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
```

Expected:

```text
TraceUSB portable package prepared at: D:\Projects\TraceUSB\dist\TraceUSB-portable
```

- [ ] **Step 6: Run portable happy-path smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-trace001-post-trace002
```

Expected: smoke exits 0 and includes:

```text
scenario_status=200
nat_trace_status=200
audit_export_status=200
command_status=200
```

- [ ] **Step 7: Verify portable package includes trace-002 files**

Run:

```powershell
Test-Path dist\TraceUSB-portable\samples\scenarios\multi-hop-trace-002\golden_assertions.json
Test-Path dist\TraceUSB-portable\samples\scenarios\multi-hop-trace-002\topology.json
```

Expected:

```text
True
True
```

- [ ] **Step 8: Hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-trace001-post-trace002
netstat -ano | Select-String ':8765'
```

Expected:

```text
local.env.example
False
```

No `LISTENING` line for port `8765`.

- [ ] **Step 9: Final file checkpoint**

Run:

```powershell
Get-ChildItem scripts\gen_scenario.py,scripts\verify_scenario.py,samples\scenarios\multi-hop-trace-002,docs\design\14_ACCEPTANCE_CRITERIA.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

Expected: files exist and reflect current implementation time.

## Task 8: Final Review Checklist

**Files:**
- Review all modified/created files from this plan.

- [ ] **Step 1: Secret boundary scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|private[_-]?key)\s*[:=]\s*[A-Za-z0-9_\-]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' .
```

Expected: no real secrets. Test fixtures may contain fake values only if already present.

- [ ] **Step 2: Confirm no overclaim in status matrix**

Run:

```powershell
Select-String -Path docs\design\22_P0_STATUS_MATRIX.md -Pattern 'Complex synthetic scenario verification|verify_status=passed|trace-002'
```

Expected: status matrix mentions trace-002 only with actual verification evidence from this run.

- [ ] **Step 3: Stop condition**

Do not mark the long-running project goal complete. This slice advances the project but does not complete the overall TraceUSB product objective.
