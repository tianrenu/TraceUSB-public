# Linux Quick Triage Analysis v1 Design

## 1. Context

TraceUSB P1 has now verified the core investigation workbench chain: Investigation Notebook, AI Context, Artifact Viewer, Customer Request Pack, Blocker Recovery, Web Log Analysis, Case Evidence Bundle, Evidence Pack retrieval, and Investigation Review Export.

The remaining P1 gap with the highest investigation value is Linux Quick Triage. The product is still Windows-first for runtime and portable smoke, so v1 must analyze imported Linux triage outputs offline instead of attempting SSH, remote agent, or live Linux collection.

## 2. Claude External Review Summary

`strategic-claude-review` was run after Investigation Review Export v1. Claude recommended **Linux Quick Triage Analysis v1** as the next slice, ranked above graph image/report visual polish, rich mapping wizard, release signing, or external cases root.

Key recommendations accepted:

* v1 must be a pure offline parser/analyzer for already-imported Linux command output Evidence.
* Do not implement SSH, remote execution, remote agent, or Linux command collection.
* Use synthetic Linux fixture output for portable smoke on Windows.
* Reuse the Web Log Analysis pattern: preview is read-only; commit writes derived artifact + audit; observations enter Timeline; heuristic findings remain `advisory / not confirmed`.
* Do not write Graph / Task / Command / EvidenceRecord / confirmed fact.

## 3. Codex Integrated Judgment

Codex agrees with the review. Linux Quick Triage Analysis v1 closes a documented P1 capability while staying compatible with TraceUSB's current packaging and validation model.

The right first slice is not a Linux collector. It is a deterministic analysis layer that consumes existing Evidence with controlled Linux triage source types and produces a bounded review artifact. A later slice can add AI Direct Command prompts, SSH workflow helpers, or customer-side collection guidance if needed.

## 4. Goals

1. Add deterministic Linux triage parsing for imported Linux command output Evidence.
2. Detect a small set of high-signal suspicious observations:
   * suspicious process path or hidden executable;
   * suspicious outbound network connection;
   * suspicious listening service;
   * suspicious cron persistence;
   * suspicious systemd service persistence;
   * SSH auth failure burst.
3. Provide preview and commit modes.
4. Commit writes one derived JSON artifact and one `linux_triage_analysis.committed` audit event.
5. Committed observations are visible in Investigation Timeline as `linux_event`.
6. Add an Investigation Notebook panel for preview/commit and result display.
7. Extend portable smoke with synthetic Linux Evidence and regression keys.

## 5. Non-Goals

* No SSH, WinRM, remote shell, remote agent, rsync, scp, or Linux command execution.
* No AI/LLM analysis.
* No threat intelligence lookup, GeoIP, DNS reverse lookup, YARA, Sigma, EDR, or SIEM behavior.
* No confirmed compromise conclusion.
* No Graph / Task / Command / EvidenceRecord write.
* No default redaction, approval gate, dangerous command blocking, or command whitelist.
* No broad distro/vendor support claim.
* No binary memory/disk artifact parsing.

## 6. Evidence Inputs

v1 scans current case Evidence records with these source types:

* `linux_processes`
* `linux_network`
* `linux_cron`
* `linux_systemd`
* `auth_log`

The source types represent already-imported text files or pasted text. They can be produced by a customer, operator, or future collector, but this slice only parses what is already stored as Evidence.

Supported v1 formats:

* `ps aux` style process listing.
* `ss -tulpen` / `ss -tunap` style network output.
* `netstat -tunap` style network output.
* `crontab -l` and `/etc/cron*` style cron lines.
* `systemctl list-unit-files` / service unit text snippets.
* Standard Linux `auth.log` SSH failed/accepted password lines, reusing assumptions from Web Log Analysis where practical.

Unsupported or malformed lines produce bounded warnings and `skipped_count`; they do not fail the whole request.

## 7. API Contract

`POST /api/cases/{case_id}/linux-triage-analysis`

Request:

```json
{
  "commit": false,
  "assume_year": 2026
}
```

Fields:

* `commit`: default `false`; preview is read-only.
* `assume_year`: optional year for auth log timestamps without year.

Response:

```json
{
  "schema_version": "traceusb.linux_triage_analysis.v1",
  "case_id": "CASE-...",
  "commit": false,
  "generated_at": "2026-07-01T00:00:00+00:00",
  "summary": {
    "input_evidence_count": 5,
    "process_count": 10,
    "network_connection_count": 6,
    "cron_entry_count": 3,
    "systemd_unit_count": 3,
    "auth_event_count": 4,
    "finding_count": 5,
    "hypothesis_count": 5,
    "skipped_count": 0
  },
  "processes": [],
  "network_connections": [],
  "cron_entries": [],
  "systemd_units": [],
  "auth_events": [],
  "findings": [],
  "hypotheses": [],
  "blockers": [],
  "artifact": null,
  "audit": null,
  "side_effects": {},
  "warnings": []
}
```

Commit response additionally includes:

```json
{
  "artifact": {
    "abs_path": "D:/TraceUSB/cases/CASE-.../derived/linux-triage/linux-triage-analysis-....json",
    "rel_path": "cases/CASE-.../derived/linux-triage/linux-triage-analysis-....json",
    "sha256": "..."
  },
  "audit": {
    "action_type": "linux_triage_analysis.committed",
    "audit_id": "AUD-..."
  }
}
```

## 8. Artifact Model

Saved artifacts live under:

```text
cases/<case_id>/derived/linux-triage/
  linux-triage-analysis-<timestamp>.json
```

Artifact content excludes response-only `artifact` and `audit` fields, following the Web Log Analysis pattern. It includes raw parsed observations, findings, hypotheses, side effects, and bounded warnings.

## 9. Finding Rules

All findings are heuristic. Every finding and hypothesis must have:

* `evidence_ids`
* `advisory=true`
* `confirmed_fact=false`
* `reason`
* `event_uids` or observation IDs

Initial deterministic rules:

* `linux_suspicious_process_path`: process executable or command path includes `/tmp/`, `/var/tmp/`, `/dev/shm/`, `/run/shm/`, hidden dotfile path, or deleted executable marker.
* `linux_suspicious_outbound_connection`: non-local established outbound connection to a public IP from a suspicious process context when parseable, or to an IOC already present in Evidence/Graph context when available.
* `linux_suspicious_listener`: listening service with suspicious process path or unusual high port.
* `linux_cron_persistence`: cron line launching shell, curl/wget, Python/Perl, `/tmp`, `/dev/shm`, base64, or encoded command.
* `linux_systemd_persistence`: enabled service whose unit/exec path includes suspicious locations or command download/execute pattern.
* `linux_auth_failure_burst`: repeated SSH failed password events from the same source IP within a bounded time window.

Rules must remain conservative and explainable. They are detection hints, not incident conclusions.

## 10. Timeline Integration

`GET /api/cases/{case_id}/timeline` gains a new source type:

* `linux_event`

Timeline reads only committed Linux triage artifacts. It does not parse Evidence lazily.

Timeline events include:

* parsed auth event times when available;
* artifact generated time for observations without event time;
* `time_source=event_level` for parsed timestamps and `time_source=artifact_level` for derived observation timestamps;
* `provider=linux_triage_analysis`;
* `channel` set to `linux_processes`, `linux_network`, `linux_cron`, `linux_systemd`, `auth_log`, or `linux_triage_analysis`;
* Evidence ID for every event.

## 11. UI Design

Investigation Notebook adds `Linux Quick Triage` panel after Web Log Analysis.

Controls:

* `运行 Linux Triage Preview`
* `写入 Linux Triage Artifact`
* optional `assume_year`

Display:

* process / network / cron / systemd / auth / finding / hypothesis counts;
* top findings with kind, severity, Evidence IDs, and reason;
* artifact rel path and SHA256 after commit;
* audit action;
* boundary text: `advisory / not confirmed`, `offline parser`, `no SSH / no command execution`.

The UI must not imply Linux live collection or confirmed compromise.

## 12. Evidence Pack / Bundle / Review Integration

No special write-path integration is required. Existing artifact allowlists should include `derived/linux-triage/*.json` where relevant:

* Evidence Pack can retrieve Linux triage derived artifact snippets.
* Case Evidence Bundle can include Linux triage derived artifacts.
* Investigation Review can list Linux triage derived artifacts and keep findings as hypotheses.

If an allowlist already scans `derived/**/*.json`, only tests/smoke need to prove this remains covered.

## 13. Side Effects

Preview:

```json
{
  "writes_case_db": false,
  "writes_files": false,
  "writes_audit": false,
  "writes_graph": false,
  "writes_tasks": false,
  "writes_commands": false,
  "writes_evidence": false,
  "calls_llm": false,
  "executes_commands": false,
  "creates_confirmed_fact": false
}
```

Commit:

```json
{
  "writes_case_db": true,
  "writes_files": true,
  "writes_audit": true,
  "writes_graph": false,
  "writes_tasks": false,
  "writes_commands": false,
  "writes_evidence": false,
  "calls_llm": false,
  "executes_commands": false,
  "creates_confirmed_fact": false
}
```

`writes_case_db=true` only reflects the audit append. It does not create or modify Evidence, Graph, Task, or Command records.

## 14. Tests

Backend focused tests:

1. parser extracts process, network, cron, systemd, and auth observations from synthetic Linux outputs;
2. preview returns findings/hypotheses but preserves Graph / Task / Command / Evidence / Audit state;
3. commit writes artifact and `linux_triage_analysis.committed` audit;
4. all findings/hypotheses are `advisory=true`, `confirmed_fact=false`, and Evidence ID backed;
5. malformed inputs produce warnings, not crashes;
6. Timeline includes `linux_event` with Evidence ID after commit;
7. API returns 200 for preview/commit, 404 for missing case, and no secret leakage.

Frontend tests:

1. API client exposes Linux triage request/response contract;
2. Investigation Notebook renders Linux Quick Triage panel;
3. UI contains `offline parser`, `no SSH`, `no command execution`, `advisory`, and `not confirmed` copy.

Smoke helper tests:

* static check for new portable smoke keys.

## 15. Portable Smoke Keys

Portable smoke must import or paste synthetic Linux Evidence, run preview and commit, read Timeline, and print/gate:

```text
linux_process_import_status=200
linux_network_import_status=200
linux_cron_import_status=200
linux_systemd_import_status=200
linux_triage_preview_status=200
linux_triage_commit_status=200
linux_suspicious_process_flagged=True
linux_suspicious_network_flagged=True
linux_persistence_flagged=True
linux_auth_failure_burst_flagged=True
linux_triage_artifact_exists=True
linux_triage_audit_present=True
linux_event_in_timeline=True
linux_event_has_evidence_id=True
linux_triage_no_confirmed_fact=True
linux_suspicious_is_hypothesis=True
linux_triage_no_graph_task_command_side_effect=True
```

## 16. Documentation Updates

Update:

* `docs/design/07_COLLECTORS.md`
* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/21_PORTABLE_PACKAGING.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Status matrix must stay pending until backend, frontend, portable build, portable smoke, hygiene, and checkpoint are complete.

## 17. Risks

* Heuristic overclaiming: mitigate by forcing all findings into hypotheses and never confirmed facts.
* Parser fragility: mitigate with narrow supported formats, bounded warnings, and no broad vendor/distro claims.
* Scope creep into remote collection: mitigate with explicit non-goal and no execution code path.
* Timeline time uncertainty: use parsed auth timestamps where available; otherwise mark artifact-level time rather than fabricating event time.
* Smoke growth: keep fixtures small and deterministic.

## 18. Acceptance Criteria

1. Linux triage preview and commit endpoints work.
2. Commit writes a derived artifact and audit event.
3. Preview is no-side-effect.
4. Findings are Evidence ID backed and stay advisory / not confirmed.
5. Timeline exposes committed Linux observations as `linux_event`.
6. Investigation Notebook exposes Linux Quick Triage controls and boundaries.
7. Portable smoke verifies the full chain using synthetic Linux outputs on Windows.
8. Status matrix and checkpoint record exact verification evidence.

## 19. Spec Self-Review

* Placeholder scan: no TBD/TODO placeholders.
* Scope check: one P1 deterministic offline analysis slice.
* Boundary check: no remote execution, no LLM, no Graph/Task/Command/EvidenceRecord writes, no confirmed compromise.
* Verification check: backend, frontend, smoke, docs, and checkpoint are covered.
