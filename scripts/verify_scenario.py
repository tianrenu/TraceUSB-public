from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.paths import RuntimePaths  # noqa: E402
from app.services.scenario_verify import (  # noqa: E402
    ScenarioVerifyOptions,
    verify_scenario,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a TraceUSB scenario against golden assertions.")
    parser.add_argument("--scenario-id", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--home", default=None)
    args = parser.parse_args()

    if args.home:
        os.environ["TRACEUSB_HOME"] = str(Path(args.home).resolve())

    runtime = RuntimePaths.from_home(os.environ.get("TRACEUSB_HOME", PROJECT_ROOT))
    scenario_dir = PROJECT_ROOT / "samples" / "scenarios" / args.scenario_id
    try:
        result = verify_scenario(
            runtime=runtime,
            scenario_dir=scenario_dir,
            options=ScenarioVerifyOptions(
                scenario_id=args.scenario_id,
                case_id=args.case_id,
                keep_case=True,
            ),
        )
    except Exception as exc:
        print("verify_status=failed")
        print(f"error={exc}")
        return 1

    for line in result["evidence_lines"]:
        print(line)
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
