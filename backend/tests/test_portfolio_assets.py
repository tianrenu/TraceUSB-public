from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_portfolio_assets.py"
SPEC = importlib.util.spec_from_file_location("check_portfolio_assets", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
portfolio_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = portfolio_module
SPEC.loader.exec_module(portfolio_module)


def test_current_repository_portfolio_assets_pass():
    report = portfolio_module.validate_portfolio_assets(REPO_ROOT)
    manifest = json.loads(
        (REPO_ROOT / "docs" / "assets" / "portfolio" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    assert report["status"] == "pass"
    assert report["errors"] == []
    assert len(report["assets"]) == 5
    assert {asset["width"] for asset in report["assets"]} == {1425, 1440}
    assert {asset["height"] for asset in report["assets"]} == {891, 900}
    assert (
        manifest["provenance"]["license_review_status"]
        == "wave_d4_engineering_review_complete_human_attestation_pending"
    )
    assert (
        manifest["provenance"]["engineering_review"][
            "human_manual_review_ledger_complete"
        ]
        is False
    )
    assert all(
        not (REPO_ROOT / asset["path"]).is_symlink() for asset in manifest["assets"]
    )
