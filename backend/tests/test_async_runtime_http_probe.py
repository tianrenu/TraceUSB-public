import importlib.util
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace


ROOT = Path(__file__).resolve().parents[2]
PROBE_PATH = ROOT / "scripts" / "probe_async_runtime_http.py"
SPEC = importlib.util.spec_from_file_location("probe_async_runtime_http", PROBE_PATH)
probe = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(probe)


def test_remove_owned_external_probe_case_removes_only_exact_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    owned = create_case_workspace(
        runtime,
        "CASE-20260722-ASYNC-OWNED",
        "Owned",
        "Synthetic",
    )
    sibling = create_case_workspace(
        runtime,
        "CASE-20260722-ASYNC-SIBLING",
        "Sibling",
        "Synthetic",
    )

    probe._remove_owned_external_probe_case(
        runtime,
        case_id="CASE-20260722-ASYNC-OWNED",
    )

    assert not owned.case_dir_abs.exists()
    assert sibling.case_dir_abs.is_dir()


def test_remove_owned_external_probe_case_rejects_missing_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(probe.AsyncHttpProbeError, match="path is invalid"):
        probe._remove_owned_external_probe_case(
            runtime,
            case_id="CASE-20260722-ASYNC-MISSING",
        )
