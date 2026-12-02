"""Write the API snapshots the frontend types are generated from:

    ENVIRONMENT=test python -m app.scripts.export_openapi

``frontend/openapi.json`` (public API, without the development-only ``/api/v1/dev/`` paths) and
``frontend/openapi.staff.json`` (the staff service, security plan stage C). Then run
``npm run gen:api`` in ``frontend/``.
"""

from __future__ import annotations

import json
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[3] / "frontend"


def specs() -> dict[str, dict]:
    from app.main import create_app
    from app.staff_main import create_staff_app

    public = create_app().openapi()
    public["paths"] = {k: v for k, v in public["paths"].items() if not k.startswith("/api/v1/dev/")}
    return {"openapi.json": public, "openapi.staff.json": create_staff_app().openapi()}


def main() -> None:
    for name, spec in specs().items():
        (FRONTEND / name).write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote frontend/{name}")


if __name__ == "__main__":
    main()
