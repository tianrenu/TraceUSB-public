# TraceUSB Packaging

P0 packaging uses a thin PyInstaller launcher plus an external Python runtime.

## Build

Install build dependencies when PyInstaller is missing:

```powershell
python -m pip install -r packaging\requirements-build.txt
```

Create a portable directory:

```powershell
scripts\build_portable.ps1 -Clean
```

By default this creates `TraceUSB.exe` and a local venv runtime for smoke verification. For a real cross-machine USB/SSD package, prefer `-RuntimePythonSource` with a prepared embedded/portable Python directory.

Recreate the local smoke venv runtime:

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

Create a package using a prepared embedded/portable Python directory:

```powershell
scripts\build_portable.ps1 -Clean -RuntimePythonSource E:\prepared-python-runtime
```

## Smoke

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable
```

The smoke test checks health, frontend static HTML, settings, built-in scenario import, and one `cmd` command execution with output path validation. It removes its smoke case by default; use `--keep-case` only for debugging.
