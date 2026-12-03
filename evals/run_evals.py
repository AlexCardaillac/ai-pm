"""Real-model agent evals. Run through `just evals --model <id>`.

Milestone 0 stub: the runner arrives with the agent in Milestone 3. Until then it only
checks that `cases.yaml` parses and reports how many cases exist.
"""

import argparse
from pathlib import Path

import yaml

CASES_FILE = Path(__file__).resolve().parent / "cases.yaml"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="model id to evaluate, e.g. gemini-3.5-flash-lite")
    args = parser.parse_args()

    data = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8")) or {}
    cases = data.get("cases") or []
    print(f"{len(cases)} eval cases in {CASES_FILE.name}; model={args.model or '(default)'}")
    print("The eval runner is not implemented yet (Milestone 3).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
