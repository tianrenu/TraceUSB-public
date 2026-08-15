from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.paths import RuntimePaths  # noqa: E402
from app.services.runtime_health import collect_runtime_health  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only cross-Case Codex Runtime health summary."
    )
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--require-no-active", action="store_true")
    args = parser.parse_args()

    payload = collect_runtime_health(RuntimePaths.from_home(args.traceusb_home))
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    if args.require_no_active and not payload["switch_safe"]:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
