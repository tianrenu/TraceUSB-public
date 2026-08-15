from pathlib import Path

from app.services.importers import load_csv_rows, load_text
from app.services.ioc import extract_ipv4s
from app.services.progress_notes import PROGRESS_NOTE_SECTION_TITLES, render_progress_note


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-001"


def _sections(markdown: str) -> list[str]:
    return [line for line in markdown.splitlines() if line.startswith("#")]


def test_p0_multi_hop_synthetic_scenario_smoke():
    bulletin = load_text(SCENARIO / "01_bulletin.txt")
    firewall_rows = load_csv_rows(SCENARIO / "02_boundary_firewall.csv")
    nat_rows = load_csv_rows(SCENARIO / "05_router_nat.csv")
    dhcp_rows = load_csv_rows(SCENARIO / "06_dhcp_inventory.csv")
    process_rows = load_csv_rows(SCENARIO / "08_windows_processes.csv")

    bulletin_iocs = extract_ipv4s(bulletin)
    assert "203.0.113.23" in bulletin_iocs
    assert "203.0.113.10" in bulletin_iocs

    firewall_hit = next(
        row
        for row in firewall_rows
        if row["src_ip"] == "10.10.0.1" and row["dst_ip"] == "203.0.113.23"
    )
    assert firewall_hit["nat_src_ip"] == "203.0.113.10"

    nat_hit = next(row for row in nat_rows if row["inside_local_ip"] == "192.168.50.23")
    assert nat_hit["inside_global_ip"] == "10.10.0.1"
    assert nat_hit["outside_global_ip"] == "203.0.113.23"

    dhcp_hit = next(row for row in dhcp_rows if row["ip"] == "192.168.50.23")
    assert dhcp_hit["hostname"] == "WIN-FIN-023"

    process_hit = next(
        row
        for row in process_rows
        if row["process_name"] == "svhost.exe" and row["signature_status"] == "unsigned"
    )
    assert process_hit["hostname"] == "WIN-FIN-023"

    note = render_progress_note(
        current_progress=(
            "已从通报 IOC 203.0.113.23 回溯到边界防火墙源地址 10.10.0.1，"
            "并通过路由器 NAT 与 DHCP 定位到 WIN-FIN-023。"
        ),
        facts=[
            "EV-BULLETIN-001 显示通报 IOC 包含 203.0.113.23 与 203.0.113.10。",
            "EV-FW-001 显示 10.10.0.1 与 203.0.113.23 存在 HTTPS 通信。",
            "EV-NAT-001 显示 192.168.50.23 经 10.10.0.1 访问 203.0.113.23。",
            "EV-DHCP-001 显示 192.168.50.23 映射到 WIN-FIN-023。",
        ],
        judgment="WIN-FIN-023 是当前优先取证主机；该判断需要主机持久化证据继续验证。",
        high_confidence_judgments=[
            "EV-FW-001、EV-NAT-001 与 EV-DHCP-001 共同支持 WIN-FIN-023 作为下游主机。"
        ],
        hypotheses=[
            "WIN-FIN-023 上的 unsigned svhost.exe 可能与异常外联相关，需要进一步采集启动项、计划任务和文件 hash。"
        ],
        bottlenecks=["当前瓶颈是尚未完成 WIN-FIN-023 的 Windows Persistence Triage。"],
        customer_questions=["请确认 WIN-FIN-023 当前是否可进行现场快速取证。"],
        executed_commands=[],
        new_evidence_ids=[
            "EV-BULLETIN-001",
            "EV-FW-001",
            "EV-NAT-001",
            "EV-DHCP-001",
            "EV-PROC-001",
        ],
        next_steps=["对 WIN-FIN-023 执行 Windows Persistence Triage。"],
    )

    assert _sections(note) == PROGRESS_NOTE_SECTION_TITLES
    assert "WIN-FIN-023" in note
    assert "当前瓶颈" in note
    assert "Windows Persistence Triage" in note
    assert "## 当前待验证假设" in note

    hypotheses_section = note.split("## 当前待验证假设", maxsplit=1)[1].split(
        "## 当前瓶颈", maxsplit=1
    )[0]
    facts_section = note.split("## 已证实事实", maxsplit=1)[1].split(
        "## 当前判断", maxsplit=1
    )[0]
    assert "可能与异常外联相关" in hypotheses_section
    assert "可能与异常外联相关" not in facts_section
