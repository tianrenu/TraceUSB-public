import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.cases import create_case_workspace
from app.services.builtin_mapping_templates import list_builtin_mapping_templates
from app.services.field_mapping import FieldMappingRequest, preview_field_mapping
from app.services.log_import import import_evidence_path


ROOT = Path(__file__).resolve().parents[2]


def test_list_builtin_mapping_templates_returns_sample_backed_generic_templates():
    runtime = RuntimePaths.from_home(ROOT)

    result = list_builtin_mapping_templates(runtime)

    ids = {item["template_id"] for item in result["templates"]}
    assert "BMAPT-firewall_log-boundary-cn-alt-v1" in ids
    assert "BMAPT-router_nat-generic-v1" in ids
    assert "BMAPT-dhcp-inventory-generic-v1" in ids
    assert result["canonical_schema_version"] == "v1"
    assert result["warnings"] == []
    for item in result["templates"]:
        assert item["source"] == "builtin"
        assert item["kind"] == "builtin_generic"
        assert item["verified_vendor"] is False
        assert item["canonical_schema_version"] == "v1"
        assert item["sample_basis"].startswith("samples/scenarios/")
        assert "not verified vendor support" in " ".join(item["warnings"])


def test_builtin_mapping_templates_do_not_contain_case_evidence_command_or_secret_data():
    runtime = RuntimePaths.from_home(ROOT)

    result = list_builtin_mapping_templates(runtime)
    text = json.dumps(result, ensure_ascii=False)

    assert "case_id" not in text
    assert "source_evidence_id" not in text
    assert "normalized_rel_path" not in text
    assert "stored_abs_path" not in text
    assert "command_text" not in text
    assert "MiniMax_API_KEY" not in text
    assert "api_key" not in text.lower()


def test_builtin_mapping_templates_report_malformed_files_without_failing_valid(tmp_path):
    builtin_dir = tmp_path / "templates" / "mapping" / "builtin"
    builtin_dir.mkdir(parents=True)
    (builtin_dir / "bad.json").write_text("{bad json", encoding="utf-8")
    source = (
        ROOT
        / "templates"
        / "mapping"
        / "builtin"
        / "BMAPT-firewall_log-boundary-cn-alt-v1.json"
    )
    (builtin_dir / source.name).write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = list_builtin_mapping_templates(RuntimePaths.from_home(tmp_path))

    assert [item["template_id"] for item in result["templates"]] == [
        "BMAPT-firewall_log-boundary-cn-alt-v1"
    ]
    assert len(result["warnings"]) == 1
    assert result["warnings"][0]["type"] == "builtin_mapping_template_load_failed"


def test_builtin_mapping_templates_report_schema_mismatch(tmp_path):
    builtin_dir = tmp_path / "templates" / "mapping" / "builtin"
    builtin_dir.mkdir(parents=True)
    source = (
        ROOT
        / "templates"
        / "mapping"
        / "builtin"
        / "BMAPT-firewall_log-boundary-cn-alt-v1.json"
    )
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["canonical_schema_version"] = "v0"
    (builtin_dir / source.name).write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    result = list_builtin_mapping_templates(RuntimePaths.from_home(tmp_path))

    assert result["templates"] == []
    assert result["warnings"][0]["type"] == "builtin_mapping_template_load_failed"
    assert "canonical schema version" in result["warnings"][0]["message"]


def test_builtin_mapping_templates_preview_against_declared_samples(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260629-builtin-template-preview",
        "Built-in Template Preview Case",
        "Synthetic Lab",
    )
    builtin_templates = list_builtin_mapping_templates(RuntimePaths.from_home(ROOT))[
        "templates"
    ]

    for template in builtin_templates:
        imported = import_evidence_path(
            runtime,
            case.case_id,
            ROOT / template["sample_basis"],
            "generic_log",
        )

        result = preview_field_mapping(
            runtime,
            case.case_id,
            FieldMappingRequest(
                evidence_id=imported.evidence_id,
                target_source_type=template["target_source_type"],
                column_map=template["column_map"],
                constants=template["constants"],
                time_format=template["time_format"],
                preview_limit=2,
            ),
        )

        assert result["missing_required_fields"] == []
        assert result["missing_source_columns"] == []
        assert result["time_parse_warnings"] == []
        assert result["row_count_previewed"] >= 1


def test_api_lists_builtin_mapping_templates_without_case_or_secret(tmp_path, monkeypatch):
    secret_key = "builtin-template-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(ROOT))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)

    response = client.get("/api/imports/mapping/builtin-templates")

    assert response.status_code == 200
    payload = response.json()
    assert payload["canonical_schema_version"] == "v1"
    assert len(payload["templates"]) >= 3
    assert any(
        item["template_id"] == "BMAPT-firewall_log-boundary-cn-alt-v1"
        for item in payload["templates"]
    )
    assert all(item["source"] == "builtin" for item in payload["templates"])
    assert all(item["kind"] == "builtin_generic" for item in payload["templates"])
    assert all(item["verified_vendor"] is False for item in payload["templates"])
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
    assert not (tmp_path / "cases").exists()
