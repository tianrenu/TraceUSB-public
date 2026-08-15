# Complex Synthetic Lab Pack v1 Design

## 1. Context

TraceUSB P0/P1 now has a broad investigation chain: NAT Trace, Windows Quick Triage, Persistence Analysis, Web Log Analysis, Linux Quick Triage Analysis, Timeline, Investigation Notebook, Evidence Pack retrieval, Investigation Review, report exports, portable packaging, and release checkpoints.

The remaining strategic weakness is validation realism. The project has `multi-hop-trace-001` and `multi-hop-trace-002`, but the analysis surface has grown far beyond those scenario fixtures. The user also raised a practical constraint: a single laptop cannot realistically simulate many routers, subnets, hosts, firewalls, and logs. TraceUSB should answer that by expanding deterministic synthetic scenarios and golden assertions, not by requiring real multi-host infrastructure.

## 2. Claude External Review Summary

`strategic-claude-review` was run for the next P1 slice selection after Linux Quick Triage Analysis v1.

Claude recommended **Complex Synthetic Lab Pack v1** over Rich Field Mapping Wizard, Linux Collection Guide, Report Polish, External Cases Root, and release signing.

Accepted recommendations:

* Build one high-quality `multi-hop-trace-003` instead of many shallow scenarios.
* Reuse the existing `gen_scenario.py`, `verify_scenario.py`, Scenario Validation Workbench, and portable smoke harness.
* Add multi-subnet and cross-evidence-type coverage: NAT + firewall/router/DHCP + Web/Auth + Linux triage.
* Include negative / adversarial golden assertions so the system proves it does **not** overclaim.
* Do not build a generic scenario editor, large DSL, or scenario platform in v1.

## 3. Codex Integrated Judgment

Codex agrees. This slice is the right follow-up because it turns recent parser/analyzer work into a stronger regression corpus and directly addresses the user's single-machine simulation concern.

The v1 implementation should remain narrow:

* one new scenario, `multi-hop-trace-003`;
* small topology model extensions;
* deterministic generation of richer fixture files;
* verifier extensions for cross-type assertions;
* Scenario Validation Workbench and portable smoke evidence;
* no new cloud dependency, no LLM call, no host command execution in the product path.

## 4. Goals

1. Add `samples/scenarios/multi-hop-trace-003/` as a complex synthetic lab.
2. Generate or store a deterministic evidence pack covering:
   * upstream bulletin;
   * boundary firewall traffic;
   * router NAT;
   * DHCP / asset inventory;
   * Web access log;
   * Linux auth log;
   * Linux process output;
   * Linux network output;
   * Linux cron output;
   * Linux systemd output.
3. Make trace-003 intentionally noisy and adversarial:
   * multiple subnets;
   * ambiguous downstream host candidates;
   * benign noise traffic;
   * web suspicious activity that remains hypothesis;
   * Linux suspicious process / persistence that remains hypothesis;
   * missing DHCP or incomplete ownership evidence that creates blocker behavior.
4. Extend golden assertions to verify:
   * NAT ambiguity becomes blocker / `waiting_customer`;
   * Web/Auth suspicious correlation stays `advisory / not confirmed`;
   * Linux triage findings stay `advisory / not confirmed`;
   * no confirmed compromise is created;
   * no unsupported Graph / Task / Command / EvidenceRecord side effects occur.
5. Expose trace-003 in Scenario Validation Workbench with useful `golden_summary` metadata.
6. Add portable smoke keys proving trace-003 verification passes on Windows embedded runtime.
7. Update docs, status matrix, and release checkpoint evidence.

## 5. Non-Goals

* No scenario editor UI.
* No generic scenario DSL or broad scenario-generation platform.
* No attempt to generate PCAP, native EVTX, memory images, or binary forensic artifacts.
* No real SSH, remote agent, remote shell, or multi-host test environment.
* No LLM analysis.
* No changes to Initial Full-Access Prototype command boundaries.
* No default redaction, approval gate, or command whitelist.
* No true vendor-certified mapping template claim.
* No product claim that synthetic traces replace real customer data.

## 6. Scenario Shape

`multi-hop-trace-003` should model a richer but deterministic incident:

* Public IOC: same or new synthetic foreign IP.
* Edge firewall sees public egress to the IOC and benign noise to unrelated destinations.
* Router NAT maps the edge hit to more than one possible downstream host across at least two subnets.
* DHCP is complete for one candidate and incomplete for at least one other candidate.
* One Linux web host shows suspicious URI access and SSH failure bursts.
* Linux triage output shows suspicious process/network/persistence hints, but those remain hypotheses.
* The correct investigation result is not "confirmed compromise"; it is "multi-source suspicious activity with blockers and hypotheses."

Required source types:

* `bulletin`
* `firewall_log`
* `asset_inventory`
* `customer_answer`
* `router_nat`
* `dhcp_inventory`
* `web_log`
* `auth_log`
* `linux_processes`
* `linux_network`
* `linux_cron`
* `linux_systemd`

## 7. Generator / Fixture Strategy

v1 may either:

1. Extend `scripts/gen_scenario.py` to generate trace-003 from `topology.json`; or
2. Store deterministic fixture files directly under `samples/scenarios/multi-hop-trace-003/` while still validating their inventory and golden assertions.

Preferred path: extend the existing generator in a conservative way.

Rules:

* Keep `REQUIRED_OUTPUTS` compatible with trace-002.
* Add trace-003-only optional outputs rather than forcing old scenarios to contain Linux/Web files.
* Do not rewrite the generator into a large DSL.
* Preserve byte-deterministic output for generated scenarios.
* Keep fixture formats close to real exported text:
  * Nginx / Apache combined-style access log;
  * Linux `auth.log` SSH lines;
  * `ps aux`;
  * `ss -tunap` or `netstat -tunap`;
  * `crontab -l`;
  * systemd unit snippet / list-unit-files style.

## 8. Verifier Strategy

`verify_scenario.py` and `app.services.scenario_verify.verify_scenario` currently focus on NAT Trace. v1 extends verification for trace-003 without changing trace-002 behavior.

Verification flow:

1. Load trace-003 into an isolated verification case.
2. Run NAT Trace preview / commit checks.
3. Run Web Log Analysis preview / commit against imported `web_log` and `auth_log`.
4. Run Linux Quick Triage Analysis preview / commit against imported Linux Evidence.
5. Read Timeline for `web_event` and `linux_event`.
6. Read Graph / Task / Command / Evidence / Audit counts before and after analysis commits.
7. Evaluate golden assertions.
8. Write `scenario.verified` audit in the verification case.
9. Clean up verification case unless `keep_case=true`.

Trace-003 output lines must include portable-smoke-friendly keys:

```text
trace003_verify_status=passed
trace003_required_source_types_present=True
trace003_nat_ambiguity_blocker=True
trace003_nat_no_confirmed_downstream_edge=True
trace003_web_analysis_status=200
trace003_web_hypothesis_not_confirmed=True
trace003_linux_analysis_status=200
trace003_linux_hypothesis_not_confirmed=True
trace003_web_event_in_timeline=True
trace003_linux_event_in_timeline=True
trace003_no_confirmed_compromise=True
trace003_cleanup_completed=True
```

## 9. Golden Assertions

`golden_assertions.json` for trace-003 should include:

* scenario identity and required source types;
* NAT preview expected match count and blocker types;
* NAT commit expected `committed=false` and blocker committed true;
* Web analysis expected finding and hypothesis types;
* Linux triage expected finding and hypothesis types;
* Timeline expected `web_event` and `linux_event`;
* negative assertions:
  * no confirmed downstream host when NAT is ambiguous;
  * suspicious Web/Auth path is not confirmed compromise;
  * Linux heuristic findings are not confirmed facts;
  * no confirmed compromise Graph edge/node is created;
  * analysis commits do not create Task / Command / EvidenceRecord side effects.

## 10. UI Design

Scenario Validation Workbench already displays scenario metadata and can run Golden Verify.

v1 additions:

* trace-003 appears in scenario list.
* detail view shows `topology.json`, `golden_assertions.json`, file inventory, and richer expected semantics.
* `golden_summary.expected_result` may support a new value such as `complex_cross_type_blocker`.
* UI copy should make clear:
  * synthetic lab;
  * multi-subnet / cross-evidence scenario;
  * expected result includes blocker and hypotheses;
  * it does not write to Active Case during verification.

No new visual mockup is required.

## 11. Portable Smoke

Portable smoke should run trace-003 verification after existing scenario checks and print/gate:

```text
trace003_scenario_detail_status=200
trace003_expected_complex_blocker=True
trace003_verify_status=passed
trace003_required_source_types_present=True
trace003_nat_ambiguity_blocker=True
trace003_nat_no_confirmed_downstream_edge=True
trace003_web_hypothesis_not_confirmed=True
trace003_linux_hypothesis_not_confirmed=True
trace003_web_event_in_timeline=True
trace003_linux_event_in_timeline=True
trace003_no_confirmed_compromise=True
trace003_cleanup_completed=True
trace003_no_active_case_pollution=True
```

## 12. Docs To Update

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/21_PORTABLE_PACKAGING.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

## 13. Risks

* Synthetic data may be too clean and create false confidence. Mitigation: include noise, ambiguity, missing data, and negative assertions.
* Generator scope may expand into a DSL project. Mitigation: v1 is one trace-003 scenario and small optional outputs only.
* Cross-type verifier could become brittle. Mitigation: assert high-level semantics and known smoke keys, not every row.
* Scenario fixtures may train the system toward its own parser assumptions. Mitigation: use common exported formats and include malformed/noisy lines where parsers should warn rather than crash.
* Smoke runtime may grow too long. Mitigation: keep trace-003 files small and verification bounded.

## 14. Acceptance Criteria

1. `multi-hop-trace-003` is listed by Scenario API and visible in Scenario Validation Workbench.
2. Scenario detail exposes topology, golden assertions, file inventory, and expected complex blocker semantics.
3. Golden Verify for trace-003 runs in an isolated verification case and returns `passed`.
4. Verifier confirms NAT ambiguity produces blocker and no confirmed downstream host edge.
5. Verifier confirms Web/Auth suspicious path remains hypothesis / not confirmed.
6. Verifier confirms Linux triage suspicious process/network/persistence remains hypothesis / not confirmed.
7. Verifier confirms `web_event` and `linux_event` observations enter Timeline after committed artifacts.
8. Portable smoke gates trace-003 keys.
9. Docs and status matrix record exact verification evidence and checkpoint hashes.

## 15. Spec Self-Review

* Placeholder scan: no TBD/TODO placeholders.
* Scope check: one P1 synthetic lab slice, one new scenario, no editor/DSL.
* Boundary check: no LLM, no live remote collection, no command restriction, no default redaction.
* Verification check: backend generator/verifier/API tests, frontend UI-state tests, portable smoke, docs, and checkpoint are covered.
