"""Write the API's OpenAPI schema to frontend/openapi.json. Run through `just openapi`.

Every feature package is loaded, enabled or not, so the frontend client always has every
feature's types. The output is stable (sorted keys), so CI can check it is up to date.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.config import Settings
from app.core.features import discover_feature_names
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "frontend" / "openapi.json"


def main() -> int:
    settings = Settings(features=",".join(discover_feature_names()))
    schema = create_app(settings).openapi()
    text = json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
