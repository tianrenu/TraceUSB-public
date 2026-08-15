from __future__ import annotations

import filecmp
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = PROJECT_ROOT / "scripts" / "gen_scenario.py"
TOPOLOGY = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-002" / "topology.json"
TRACE003_TOPOLOGY = (
    PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-003" / "topology.json"
)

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

TRACE003_OPTIONAL_FILES = [
    "14_web_access.log",
    "15_linux_auth.log",
    "16_linux_processes.txt",
    "17_linux_network.txt",
    "18_linux_cron.txt",
    "19_linux_systemd.txt",
]


def run_generator(
    out_dir: Path, topology: Path = TOPOLOGY
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(GENERATOR),
            "--topology",
            str(topology),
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
    assert (
        "ambiguous_downstream_hosts"
        in golden["nat_trace"]["preview"]["required_blocker_types"]
    )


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

    assert (
        "event_time,timezone,device_name,src_ip,src_port,dst_ip,dst_port,protocol,"
        "action,nat_src_ip"
    ) in firewall
    assert (
        "inside_local_ip,inside_local_port,inside_global_ip,inside_global_port,"
        "outside_global_ip"
    ) in nat
    assert "192.168.50.23" in nat
    assert "192.168.60.44" in nat
    assert "192.168.50.23" in dhcp
    assert "192.168.60.44" not in dhcp


def test_trace003_generator_creates_cross_type_synthetic_lab(tmp_path: Path):
    out_dir = tmp_path / "trace-003"

    result = run_generator(out_dir, topology=TRACE003_TOPOLOGY)

    assert result.returncode == 0, result.stderr
    for filename in REQUIRED_FILES + TRACE003_OPTIONAL_FILES:
        assert (out_dir / filename).is_file(), filename

    golden = json.loads((out_dir / "golden_assertions.json").read_text(encoding="utf-8"))
    assert golden["scenario_id"] == "multi-hop-trace-003"
    assert golden["expected_result"] == "complex_cross_type_blocker"
    assert set(golden["evidence"]["required_source_types"]).issuperset(
        {
            "web_log",
            "auth_log",
            "linux_processes",
            "linux_network",
            "linux_cron",
            "linux_systemd",
        }
    )
    assert golden["negative_assertions"]["no_confirmed_compromise"] is True
    assert "web_auth_candidate_path" in golden["web_log_analysis"][
        "expected_hypothesis_types"
    ]
    assert "linux_suspicious_process_path" in golden["linux_triage_analysis"][
        "expected_finding_types"
    ]

    web_access = (out_dir / "14_web_access.log").read_text(encoding="utf-8")
    auth_log = (out_dir / "15_linux_auth.log").read_text(encoding="utf-8")
    linux_processes = (out_dir / "16_linux_processes.txt").read_text(encoding="utf-8")
    linux_network = (out_dir / "17_linux_network.txt").read_text(encoding="utf-8")
    linux_cron = (out_dir / "18_linux_cron.txt").read_text(encoding="utf-8")
    linux_systemd = (out_dir / "19_linux_systemd.txt").read_text(encoding="utf-8")

    assert "/wp-admin/setup.php" in web_access or "/cgi-bin/" in web_access
    assert "+0000" in web_access
    assert auth_log.count("Failed password") >= 3
    assert "/tmp/.cache/updater" in linux_processes
    assert "203.0.113.210" in linux_network
    assert "curl" in linux_cron or "/dev/shm" in linux_cron
    assert "ExecStart" in linux_systemd


def test_trace003_generator_is_byte_deterministic(tmp_path: Path):
    first = tmp_path / "first-trace003"
    second = tmp_path / "second-trace003"

    first_result = run_generator(first, topology=TRACE003_TOPOLOGY)
    second_result = run_generator(second, topology=TRACE003_TOPOLOGY)

    assert first_result.returncode == 0, first_result.stderr
    assert second_result.returncode == 0, second_result.stderr
    for filename in REQUIRED_FILES + TRACE003_OPTIONAL_FILES:
        assert filecmp.cmp(first / filename, second / filename, shallow=False), filename
