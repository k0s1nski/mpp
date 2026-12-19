"""The client contract of ``/api/v1`` (ADR 0022), exported to ``docs/api/openapi-v1.json``.

``python -m api_contract export`` rewrites the file; ``python -m api_contract check``
fails when the API changed and the file was not regenerated. A change that breaks
an existing client must come with a new version instead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from api_version import UNVERSIONED_PREFIX, VERSION_PREFIX

CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.json"
# Browser-only routes that a client never calls.
EXCLUDED = {"/api/banking/callback"}


def openapi_v1() -> dict:
    from fastapi.openapi.utils import get_openapi

    import main

    document = get_openapi(title="Mon Pti'Pécule API", version="1", routes=main.app.routes,
                           description="Versioned client API (ADR 0022). Money is a decimal string.")
    paths = {}
    for path, operations in sorted(document.get("paths", {}).items()):
        if not path.startswith(UNVERSIONED_PREFIX + "/") or path in EXCLUDED:
            continue
        paths[VERSION_PREFIX + path[len(UNVERSIONED_PREFIX):]] = operations
    document["paths"] = paths
    return document


def render(document: dict) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "check"
    text = render(openapi_v1())
    if command == "export":
        CONTRACT.parent.mkdir(parents=True, exist_ok=True)
        CONTRACT.write_text(text)
        print(f"Wrote {CONTRACT}")
        return 0
    if not CONTRACT.exists() or CONTRACT.read_text() != text:
        print("docs/api/openapi-v1.json is out of date: run `make openapi` and commit it.", file=sys.stderr)
        return 1
    print("API contract is current.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
