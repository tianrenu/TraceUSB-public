# TraceUSB Scenario Generator 与 trace-002 Golden Verification 设计

## 1. 目标

本设计用于解决单机开发环境无法真实搭建多路由、多子网、多主机、防火墙网络的问题。

TraceUSB 的核心不是实时探测网络设备，而是消费客户导出的 Evidence，并把 IOC、边界防火墙、NAT、DHCP、资产、主机取证与命令输出串成 evidence-backed 溯源链。因此复杂网络验证应以 synthetic Evidence scenario 为主，而不是搭建真实硬件 lab。

本切片目标：

1. 定义一个最小的 topology-driven scenario generator。
2. 生成 `multi-hop-trace-002`，覆盖多子网、NAT 端口复用、时间偏移、多候选和 blocker。
3. 定义 golden assertions，验证哪些结果必须是 confirmed、哪些必须停留在 blocker / hypothesis。
4. 复用现有 scenario import、NAT Trace、Evidence、Graph、Task、Audit 和 report pipeline，不新增 ingestion path。

## 2. 当前上下文

现有 P0 已验证能力包括：

- `multi-hop-trace-001` 内置样例。
- `POST /api/imports/scenarios/{scenario_id}/load` 加载样例。
- Evidence 导入、SHA256、路径双记录和 Audit。
- NAT Trace preview / commit。
- Task waiting_customer / blocker。
- Triage Correlation、Persistence Analysis、Traceability、Timeline、Progress Note、Final Draft 和 Audit Export。

现有 `backend/app/services/scenarios.py` 依赖固定文件名契约：

- `01_bulletin.txt`
- `02_boundary_firewall.csv`
- `03_asset_inventory.csv`
- `04_customer_answer.md`
- `05_router_nat.csv`
- `06_dhcp_inventory.csv`
- `07_windows_netstat.csv`
- `08_windows_processes.csv`
- `09_expected_ai_progress_note.md`
- `10_windows_services.json`
- `11_windows_startup_commands.json`
- `12_windows_run_keys.txt`
- `13_windows_scheduled_tasks.csv`

本设计保持这个契约。generator 只生成同结构目录，不改变 import endpoint。

## 3. 方案选择

### 方案 A：手写更多 scenario 文件

优点是最快。缺点是多源日志一致性靠人工维护，容易出现 firewall、NAT、DHCP、netstat 之间不一致，且难以扩展多子网、多候选和时间偏移。

### 方案 B：完整网络仿真 lab

例如 GNS3、EVE-NG、虚拟防火墙、多个 VM。优点是真实感高。缺点是成本和维护负担高，并且验证重点偏离 TraceUSB 的 Evidence pipeline。

### 方案 C：最小 topology-driven generator

定义一个受控 `topology.json`，由 deterministic script 生成固定文件名 Evidence 包和 golden assertions。它不模拟真实转发，只生成真实调查中会拿到的导出日志。

推荐方案：方案 C。

理由：

- 与 TraceUSB 的 Evidence consumer 产品定位一致。
- 单机可重复生成。
- 能刻意植入歧义、断链、噪声和负向断言。
- 不新增 runtime ingestion path，降低回归风险。

## 4. Scope

本切片包含：

- `scripts/gen_scenario.py`
- `samples/scenarios/multi-hop-trace-002/topology.json`
- generator 输出的 13 个 Evidence 文件。
- `samples/scenarios/multi-hop-trace-002/golden_assertions.json`
- `scripts/verify_scenario.py`
- backend tests 覆盖 generator 和 verifier。
- 设计文档更新，记录 validation pyramid。

本切片不包含：

- 通用 DSL 或插件系统。
- 随机场景生成。
- GNS3 / EVE-NG / 多 VM lab。
- EVTX 二进制生成。
- 浏览器 UI 向导。
- 多厂商字段映射 UI。

## 5. Topology Contract

`topology.json` 是 generator 的唯一输入。P0.5 最小字段如下：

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

Generator may support only this schema initially. Unknown fields should fail fast to avoid silent drift.

## 6. Generated Scenario Files

`scripts/gen_scenario.py --topology samples/scenarios/multi-hop-trace-002/topology.json --out samples/scenarios/multi-hop-trace-002` writes:

- `01_bulletin.txt` with IOC and public egress context.
- `02_boundary_firewall.csv` with multiple IOC hits and benign noise.
- `03_asset_inventory.csv` identifying `10.10.0.1` as router interface and hosts as endpoints.
- `04_customer_answer.md` describing router log availability and known gaps.
- `05_router_nat.csv` with two IOC-related downstream candidates and time skew.
- `06_dhcp_inventory.csv` with one candidate missing to force enrichment/blocker behavior.
- `07_windows_netstat.csv` for the true candidate and one benign host.
- `08_windows_processes.csv` with suspicious process only on evidence-backed host.
- `09_expected_ai_progress_note.md` human-readable expected investigation note.
- `10_windows_services.json`
- `11_windows_startup_commands.json`
- `12_windows_run_keys.txt`
- `13_windows_scheduled_tasks.csv`
- `golden_assertions.json`

The generated files must be deterministic: same topology input produces byte-identical output.

## 7. Golden Assertions

`golden_assertions.json` is machine-readable and should assert both positive and negative behavior.

Minimum shape:

```json
{
  "scenario_id": "multi-hop-trace-002",
  "case_id": "CASE-20260628-trace002",
  "nat_trace": {
    "preview": {
      "expected_match_count": 2,
      "expected_confidence": "ambiguous",
      "required_blocker_types": ["ambiguous_downstream_hosts"],
      "must_not_commit_confirmed_edges": true
    },
    "commit": {
      "expected_committed": false,
      "expected_blocker_committed": true,
      "required_task_status": "waiting_customer"
    }
  },
  "evidence": {
    "required_source_types": [
      "bulletin",
      "firewall_log",
      "asset_inventory",
      "router_nat",
      "dhcp_inventory",
      "windows_netstat",
      "windows_processes"
    ]
  },
  "negative_assertions": {
    "no_confirmed_downstream_host_when_ambiguous": true,
    "heuristic_only_process_not_confirmed": true
  }
}
```

The important rule is that ambiguity is success for trace-002. If NAT Trace sees multiple plausible downstream hosts, the correct product behavior is blocker / waiting_customer, not confirmed fact.

## 8. Verifier

`scripts/verify_scenario.py` should:

1. Start from existing backend service functions or TestClient, not a new import path.
2. Load the scenario through `POST /api/imports/scenarios/{scenario_id}/load`.
3. Run NAT Trace preview with `commit=false`.
4. Run NAT Trace commit with `commit=true`.
5. Read tasks, graph, evidence and audit through existing APIs or services.
6. Compare actual results to `golden_assertions.json`.
7. Print stable key/value evidence lines for smoke-style logs.
8. Exit non-zero on assertion failure.

The verifier should be deterministic and local-only. It must not call MiniMax and must not execute arbitrary commands.

## 9. Data Flow

```text
topology.json
  -> scripts/gen_scenario.py
  -> samples/scenarios/multi-hop-trace-002/*
  -> existing scenario import endpoint
  -> Evidence + case.db + Audit
  -> NAT Trace preview/commit
  -> Graph/Task/Audit readback
  -> scripts/verify_scenario.py compares golden_assertions.json
```

This keeps synthetic and real exported Evidence on the same product path after files exist.

## 10. Error Handling

Generator errors:

- Missing required topology field: fail with clear message.
- Unknown topology key: fail with clear message.
- Output directory already contains generated files: overwrite only when `--force` is passed.
- Non-deterministic timestamps are not allowed; all generated timestamps come from topology.

Verifier errors:

- Scenario not found: non-zero exit with scenario ID.
- Golden assertion missing required field: non-zero exit.
- API/service assertion failed: non-zero exit and print expected vs actual.
- Existing case directory collision: use caller-provided `--case-id` or delete only its own generated test case when explicitly requested.

## 11. Testing Strategy

Backend/script tests:

- Generator creates all required files.
- Generator is deterministic across two runs.
- Generated NAT/firewall/DHCP columns satisfy existing P0 contracts.
- `multi-hop-trace-002` is listed by `GET /api/imports/scenarios`.
- Scenario import creates Evidence for required source types.
- NAT Trace preview returns ambiguous matches and `ambiguous_downstream_hosts`.
- NAT Trace commit does not create confirmed downstream host edge when ambiguous and instead commits blocker task.
- Verifier exits 0 for trace-002.
- Verifier exits non-zero when an expected blocker is removed from golden assertions or scenario output is altered.

Release-level verification:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

python scripts\verify_scenario.py --scenario-id multi-hop-trace-002 --case-id CASE-20260628-trace002-verify
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-trace001-smoke
```

Portable smoke remains a happy-path release check on `multi-hop-trace-001`.
`multi-hop-trace-002` is intentionally ambiguous, so it is verified by `verify_scenario.py` rather than by changing smoke semantics in this slice.

## 12. Documentation Updates

Update:

- `docs/design/14_ACCEPTANCE_CRITERIA.md` with a new validation scenario for synthetic complex network ambiguity.
- `docs/design/22_P0_STATUS_MATRIX.md` after implementation, adding trace-002 generator/verifier status and fresh verification evidence.

Do not mark trace-002 verified until `verify_scenario.py` and focused tests pass.

## 13. Acceptance Criteria

The design is implemented when:

1. `multi-hop-trace-002` can be generated from `topology.json`.
2. Generated files match the existing scenario file contract.
3. Loading `multi-hop-trace-002` creates Evidence with SHA256, paths and Audit.
4. NAT Trace preview returns ambiguous downstream host candidates.
5. NAT Trace commit does not create confirmed downstream host relation for ambiguity.
6. A waiting_customer blocker task is created for manual/customer confirmation.
7. `golden_assertions.json` verifies both positive and negative expectations.
8. The verifier is deterministic and passes locally.
9. No MiniMax API key or secret value is written to scenario, logs, docs or assertions.
10. Existing trace-001 tests and portable smoke remain valid.

## 14. Open Decisions

Default decisions for implementation:

- Use Python stdlib plus PyYAML only if already available; if PyYAML is unavailable, prefer JSON topology or a minimal parser over adding a dependency.
- Keep generator under `scripts/` rather than backend app service because it is a development/test data tool.
- Keep `trace-001` as happy-path smoke default.
- Use `verify_scenario.py` as the first golden assertion runner before adding UI integration.

No user decision is required before writing the implementation plan unless the user wants a different first scenario than trace-002 ambiguity.

## 15. Self-Review Notes

- Scope is limited to scenario generation and verification; no runtime command restrictions, redaction or approval flow are introduced.
- The design preserves existing Evidence import and NAT Trace paths.
- Negative assertions are explicit, so ambiguous evidence cannot be mislabeled as successful confirmed attribution.
- The design does not require external hardware, cloud resources or multiple VMs.
