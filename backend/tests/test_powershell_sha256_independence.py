from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATHS = (
    ROOT / "scripts" / "build_agent_runtime.ps1",
    ROOT / "scripts" / "build_portable.ps1",
    ROOT / "scripts" / "package_release.ps1",
    ROOT / "scripts" / "prepare_registry_toolpack.ps1",
    ROOT / "scripts" / "prepare_tshark_toolpack.ps1",
    ROOT / "scripts" / "prepare_yara_x_toolpack.ps1",
    ROOT / "scripts" / "verify_release_on_media.ps1",
)
AUTHENTICODE_SCRIPT_PATHS = (
    ROOT / "scripts" / "prepare_tshark_toolpack.ps1",
    ROOT / "scripts" / "prepare_yara_x_toolpack.ps1",
)
PSMODULEPATH_VARIANTS = (
    pytest.param("", id="empty"),
    pytest.param(r"Z:\TraceUSB-No-Such-Modules", id="invalid"),
    pytest.param(
        "Z:\\TraceUSB-Modules\\OneDrive - \ufffd\ufffd\ufffd\\WindowsPowerShell\\Modules",
        id="synthetic-mojibake",
    ),
    pytest.param(os.environ.get("PSModulePath", ""), id="python-observed"),
)


def _powershell_function_source(script: str, name: str) -> str:
    needle = f"function {name}"
    start = script.index(needle)
    brace_start = script.index("{", start)
    depth = 0
    for index in range(brace_start, len(script)):
        char = script[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return script[start : index + 1]
    raise AssertionError(f"Function not closed: {name}")


def _write_hash_harness(
    tmp_path: Path,
    script_path: Path,
    *,
    expect_failure: bool,
) -> Path:
    source = script_path.read_text(encoding="utf-8")
    function_source = _powershell_function_source(source, "Get-FileSha256")
    if expect_failure:
        body = """
try {
    $result = Get-FileSha256 -PathValue $args[0]
    [Console]::Out.WriteLine("sha256_status=unexpected_success")
    [Console]::Out.WriteLine("sha256=$result")
    exit 0
}
catch {
    [Console]::Error.WriteLine("sha256_status=failed")
    exit 23
}
"""
    else:
        body = """
$result = Get-FileSha256 -PathValue $args[0]
[Console]::Out.WriteLine($result)
"""
    harness = tmp_path / f"{script_path.stem}-sha256-harness.ps1"
    harness.write_text(
        '$ErrorActionPreference = "Stop"\n' + function_source + "\n" + body,
        encoding="utf-8",
    )
    return harness


def _run_hash_harness(
    harness: Path,
    input_path: Path,
    *,
    psmodulepath: str,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PSModulePath"] = psmodulepath
    return subprocess.run(
        [
            "powershell",
            "-NoLogo",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
            str(input_path),
        ],
        cwd=ROOT,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )


def _powershell_ast_counts(script_path: Path) -> tuple[int, int]:
    environment = os.environ.copy()
    environment["TRACEUSB_TEST_SCRIPT_PATH"] = str(script_path)
    command = r"""
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $env:TRACEUSB_TEST_SCRIPT_PATH,
    [ref]$tokens,
    [ref]$parseErrors
)
if ($parseErrors.Count -ne 0) {
    [Console]::Error.WriteLine("powershell_parse_status=failed")
    exit 19
}
$commands = @($ast.FindAll({
    param($node)
    $node -is [System.Management.Automation.Language.CommandAst] -and
        $node.GetCommandName() -eq "Get-FileHash"
}, $true))
$helpers = @($ast.FindAll({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -eq "Get-FileSha256"
}, $true))
[Console]::Out.WriteLine("$($commands.Count)|$($helpers.Count)")
"""
    completed = subprocess.run(
        ["powershell", "-NoLogo", "-NoProfile", "-Command", command],
        cwd=ROOT,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    command_count, helper_count = completed.stdout.strip().split("|")
    return int(command_count), int(helper_count)


@pytest.mark.parametrize("script_path", SCRIPT_PATHS, ids=lambda path: path.stem)
def test_standalone_script_has_one_streaming_local_sha256_helper(
    script_path: Path,
) -> None:
    source = script_path.read_text(encoding="utf-8")

    assert "Get-FileHash" not in source
    command_count, helper_count = _powershell_ast_counts(script_path)
    assert command_count == 0
    assert helper_count == 1
    assert source.count("function Get-FileSha256") == 1
    helper = _powershell_function_source(source, "Get-FileSha256")
    assert "[System.IO.File]::OpenRead($PathValue)" in helper
    assert "[System.Security.Cryptography.SHA256]::Create()" in helper
    assert "$sha256.ComputeHash($stream)" in helper
    assert "finally" in helper
    assert "$sha256.Dispose()" in helper
    assert "$stream.Dispose()" in helper
    assert "ReadAllBytes" not in helper
    assert "certutil" not in helper.casefold()
    assert "python" not in helper.casefold()
    assert re.search(r"ToLowerInvariant\(\)", helper)


@pytest.mark.parametrize("script_path", SCRIPT_PATHS, ids=lambda path: path.stem)
@pytest.mark.parametrize("psmodulepath", PSMODULEPATH_VARIANTS)
def test_local_sha256_matches_hashlib_without_module_discovery(
    tmp_path: Path,
    script_path: Path,
    psmodulepath: str,
) -> None:
    payload = (bytes(range(256)) + b"TraceUSB-SHA256-streaming\x00") * 16_384
    fixture = tmp_path / "fixture.bin"
    fixture.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    harness = _write_hash_harness(tmp_path, script_path, expect_failure=False)

    completed = _run_hash_harness(
        harness,
        fixture,
        psmodulepath=psmodulepath,
    )

    assert completed.returncode == 0, completed.stderr
    actual = completed.stdout.strip()
    assert re.fullmatch(r"[0-9a-f]{64}", actual)
    assert actual == expected


@pytest.mark.parametrize("script_path", SCRIPT_PATHS, ids=lambda path: path.stem)
def test_local_sha256_io_failure_is_terminating_without_success_residue(
    tmp_path: Path,
    script_path: Path,
) -> None:
    missing = tmp_path / "missing-input.bin"
    harness = _write_hash_harness(tmp_path, script_path, expect_failure=True)

    completed = _run_hash_harness(
        harness,
        missing,
        psmodulepath=os.environ.get("PSModulePath", ""),
    )

    assert completed.returncode == 23
    assert "sha256_status=failed" in completed.stderr
    assert "sha256_status=unexpected_success" not in completed.stdout
    assert "sha256=" not in completed.stdout


@pytest.mark.parametrize(
    "script_path",
    AUTHENTICODE_SCRIPT_PATHS,
    ids=lambda path: path.stem,
)
def test_authenticode_scripts_resolve_builtin_security_from_pshome(
    script_path: Path,
) -> None:
    source = script_path.read_text(encoding="utf-8")

    assert source.count("function Import-BuiltInPowerShellModule") == 1
    assert '[System.IO.Path]::Combine(' in source
    assert '$PSHOME,' in source
    assert '"Microsoft.PowerShell.Security"' in source
    assert 'Import-Module -Name $manifestPath -ErrorAction Stop' in source
    assert source.index(
        'Import-BuiltInPowerShellModule -ModuleName "Microsoft.PowerShell.Security"'
    ) < source.index("$homeFull = Resolve-CanonicalExistingDirectory")
