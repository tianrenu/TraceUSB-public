from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import subprocess

import pytest

from app.services.windows_authenticode_profile import (
    WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT,
    WINDOWS_AUTHENTICODE_SCRIPT_SHA256,
    WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS,
)


def test_authenticode_profile_digest_and_offline_flags_are_locked() -> None:
    assert (
        sha256(
            WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT.encode("utf-8")
        ).hexdigest()
        == WINDOWS_AUTHENTICODE_SCRIPT_SHA256
    )
    assert WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS == 30
    assert "WTD_CACHE_ONLY_URL_RETRIEVAL" in WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    assert "WTD_REVOCATION_CHECK_NONE" in WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    assert "WTD_REVOKE_NONE" in WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    assert "WTD_STATEACTION_VERIFY" in WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    assert "WTD_STATEACTION_CLOSE" in WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    assert "WINTRUST_ACTION_GENERIC_VERIFY_V2" in (
        WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    )
    assert "Get-AuthenticodeSignature" not in (
        WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT
    )


@pytest.mark.skipif(os.name != "nt", reason="PowerShell 5.1 parser is Windows-only")
def test_authenticode_profile_is_valid_powershell_5_script(
    tmp_path: Path,
) -> None:
    script_path = tmp_path / "authenticode.ps1"
    script_path.write_text(
        WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT,
        encoding="utf-8",
        newline="\n",
    )
    parser_path = tmp_path / "parse.ps1"
    parser_path.write_text(
        (
            "param([Parameter(Mandatory=$true)][string]$TargetPath)\n"
            "$tokens=$null\n"
            "$errors=$null\n"
            "[System.Management.Automation.Language.Parser]::ParseFile("
            "$TargetPath,[ref]$tokens,[ref]$errors)|Out-Null\n"
            "if($errors.Count){\n"
            "  $errors|ForEach-Object{"
            "[Console]::Error.WriteLine($_.Message)}\n"
            "  exit 2\n"
            "}\n"
            "exit 0\n"
        ),
        encoding="utf-8",
        newline="\n",
    )
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(parser_path),
            "-TargetPath",
            str(script_path),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr.decode(
        "utf-8",
        errors="replace",
    )
