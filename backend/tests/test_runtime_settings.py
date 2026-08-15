import json

from app.services.runtime_settings import (
    DEFAULT_ACTIVE_CASE_ID,
    RuntimeSettingsState,
    choose_active_case,
    read_runtime_settings,
    runtime_settings_path,
    write_runtime_settings,
)


def test_missing_runtime_settings_returns_empty_state(tmp_path):
    state = read_runtime_settings(tmp_path / "config")

    assert state == RuntimeSettingsState(
        active_case_id=None,
        recent_case_ids=[],
        warnings=[],
    )


def test_write_runtime_settings_persists_non_secret_json(tmp_path):
    config_dir = tmp_path / "config"

    state = write_runtime_settings(
        config_dir,
        active_case_id="CASE-20260627-alpha",
        recent_case_ids=[
            "CASE-20260627-beta",
            "CASE-20260627-alpha",
            "CASE-20260627-gamma",
        ],
    )

    settings_file = runtime_settings_path(config_dir)
    payload = json.loads(settings_file.read_text(encoding="utf-8"))
    assert payload == {
        "active_case_id": "CASE-20260627-alpha",
        "recent_case_ids": [
            "CASE-20260627-alpha",
            "CASE-20260627-beta",
            "CASE-20260627-gamma",
        ],
    }
    assert state.active_case_id == "CASE-20260627-alpha"
    assert state.recent_case_ids == [
        "CASE-20260627-alpha",
        "CASE-20260627-beta",
        "CASE-20260627-gamma",
    ]


def test_write_runtime_settings_trims_active_case_id(tmp_path):
    config_dir = tmp_path / "config"

    state = write_runtime_settings(
        config_dir,
        active_case_id=" CASE-20260627-alpha ",
        recent_case_ids=["CASE-20260627-beta"],
    )

    settings_file = runtime_settings_path(config_dir)
    payload = json.loads(settings_file.read_text(encoding="utf-8"))
    assert payload == {
        "active_case_id": "CASE-20260627-alpha",
        "recent_case_ids": [
            "CASE-20260627-alpha",
            "CASE-20260627-beta",
        ],
    }
    assert state.active_case_id == "CASE-20260627-alpha"
    assert state.recent_case_ids == [
        "CASE-20260627-alpha",
        "CASE-20260627-beta",
    ]


def test_invalid_runtime_settings_json_returns_warning(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text("{invalid-json", encoding="utf-8")

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None
    assert state.recent_case_ids == []
    assert state.warnings == ["runtime_settings.json is invalid; using fallback active case."]


def test_unreadable_runtime_settings_json_returns_warning(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_bytes(b"\xff\xfe\xfa")

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None
    assert state.recent_case_ids == []
    assert state.warnings == [
        "runtime_settings.json cannot be read; using fallback active case."
    ]


def test_non_object_runtime_settings_json_returns_warning(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text("[]", encoding="utf-8")

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None
    assert state.recent_case_ids == []
    assert state.warnings == [
        "runtime_settings.json must be a JSON object; using fallback active case."
    ]


def test_read_runtime_settings_trims_active_case_id(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text(
        json.dumps(
            {
                "active_case_id": " CASE-20260627-alpha ",
                "recent_case_ids": [],
            }
        ),
        encoding="utf-8",
    )

    state = read_runtime_settings(config_dir)

    assert state.active_case_id == "CASE-20260627-alpha"


def test_read_runtime_settings_blank_active_case_id_returns_none(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text(
        json.dumps(
            {
                "active_case_id": "   ",
                "recent_case_ids": [],
            }
        ),
        encoding="utf-8",
    )

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None


def test_read_runtime_settings_non_string_active_case_id_returns_none(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text(
        json.dumps(
            {
                "active_case_id": 123,
                "recent_case_ids": [],
            }
        ),
        encoding="utf-8",
    )

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None


def test_read_runtime_settings_non_list_recent_case_ids_returns_empty_list(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text(
        json.dumps(
            {
                "active_case_id": "CASE-20260627-alpha",
                "recent_case_ids": "CASE-20260627-beta",
            }
        ),
        encoding="utf-8",
    )

    state = read_runtime_settings(config_dir)

    assert state.active_case_id == "CASE-20260627-alpha"
    assert state.recent_case_ids == []


def test_read_runtime_settings_normalizes_recent_case_ids(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text(
        json.dumps(
            {
                "active_case_id": "CASE-20260627-alpha",
                "recent_case_ids": [
                    " CASE-20260627-beta ",
                    "   ",
                    "CASE-20260627-beta",
                    "CASE-20260627-gamma",
                ],
            }
        ),
        encoding="utf-8",
    )

    state = read_runtime_settings(config_dir)

    assert state.recent_case_ids == [
        "CASE-20260627-beta",
        "CASE-20260627-gamma",
    ]


def test_choose_active_case_prefers_existing_persisted_case():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="CASE-20260627-beta",
            recent_case_ids=["CASE-20260627-beta"],
            warnings=[],
        ),
        available_case_ids=["CASE-20260627-alpha", "CASE-20260627-beta"],
    )

    assert selected.active_case_id == "CASE-20260627-beta"
    assert selected.recent_case_ids == ["CASE-20260627-beta"]
    assert selected.warnings == []


def test_choose_active_case_falls_back_to_demo_then_sorted_first_then_none():
    demo = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=["CASE-20260627-alpha", DEFAULT_ACTIVE_CASE_ID],
    )
    first = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=["CASE-20260627-zulu", "CASE-20260627-alpha"],
    )
    empty = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=[],
    )

    assert demo.active_case_id == DEFAULT_ACTIVE_CASE_ID
    assert first.active_case_id == "CASE-20260627-alpha"
    assert empty.active_case_id is None
    assert empty.warnings == [
        "No readable case exists under TRACEUSB_HOME/cases; no active case is selected."
    ]


def test_choose_active_case_warns_when_persisted_case_is_missing():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="CASE-20260627-missing",
            recent_case_ids=["CASE-20260627-missing", "CASE-20260627-alpha"],
            warnings=[],
        ),
        available_case_ids=["CASE-20260627-alpha"],
    )

    assert selected.active_case_id == "CASE-20260627-alpha"
    assert selected.recent_case_ids == ["CASE-20260627-alpha"]
    assert selected.warnings == [
        "Persisted active_case_id is not available under current TRACEUSB_HOME."
    ]


def test_choose_active_case_warning_does_not_echo_malicious_persisted_value():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="MiniMax_API_KEY",
            recent_case_ids=["MiniMax_API_KEY"],
            warnings=[],
        ),
        available_case_ids=["CASE-20260627-alpha"],
    )

    assert "MiniMax_API_KEY" not in str(selected.warnings)
    assert selected.warnings == [
        "Persisted active_case_id is not available under current TRACEUSB_HOME."
    ]


def test_choose_active_case_uses_only_no_cases_warning_when_persisted_missing_and_no_cases():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="CASE-20260627-missing",
            recent_case_ids=["CASE-20260627-missing"],
            warnings=[],
        ),
        available_case_ids=[],
    )

    assert selected.active_case_id is None
    assert selected.recent_case_ids == []
    assert selected.warnings == [
        "No readable case exists under TRACEUSB_HOME/cases; no active case is selected."
    ]


def test_recent_case_ids_are_deduplicated_and_capped(tmp_path):
    state = write_runtime_settings(
        tmp_path / "config",
        active_case_id="CASE-20260627-006",
        recent_case_ids=[
            "CASE-20260627-001",
            "CASE-20260627-002",
            "CASE-20260627-003",
            "CASE-20260627-004",
            "CASE-20260627-005",
            "CASE-20260627-006",
            "CASE-20260627-002",
        ],
    )

    assert state.recent_case_ids == [
        "CASE-20260627-006",
        "CASE-20260627-001",
        "CASE-20260627-002",
        "CASE-20260627-003",
        "CASE-20260627-004",
    ]
