from __future__ import annotations

from pathlib import Path

import pytest

from front_server.static import is_ported, load_patterns

REPO_ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = REPO_ROOT / "web" / "dist"
MANIFEST = DIST_DIR / "ported.json"

PORTED_SAMPLES = [
    "/employees/orders/print/",
    "/",
    "/login",
    "/employees/12/",
    "/me/",
    "/assistant/workspace/3/",
    "/assistant/saved/",
    "/employees/import/",
    "/employees/import/3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f/map/",
    "/employees/import/3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f/preview/",
    "/employees/import/3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f/result/",
    "/admin-app/",
    "/admin-app/demo-request/",
    "/admin-app/demo-request/new/",
    "/admin-app/demo-request/12/",
    "/admin-app/users/",
    "/admin-app/users/new/",
    "/admin-app/users/12/",
    "/admin-app/roles/",
    "/admin-app/roles/new/",
    "/admin-app/roles/3/",
    "/admin-app/company/",
    "/admin-app/assistant-settings/",
    "/admin-app/verified-queries/",
    "/admin-app/help-examples/new/",
    "/admin-app/help-examples/12/",
    "/admin-app/mcp-tokens/new/",
    "/admin-app/checklist-templates/",
    "/admin-app/departments/",
    "/admin-app/positions/",
    "/admin-app/order-templates/",
]
UNPORTED_SAMPLES = [
    "/employees/12/edit/",
    "/leave/new/",
    "/api/v1/meta",
    "/employees/orders/print/x",
    "/assistant/workspace/new/",
    "/assistant/workspace/open/5/",
    "/employees/import/3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f/run/",
    "/employees/import/template.xlsx",
    "/admin/",
    "/employees/import/3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f/rejected.xlsx",
]


@pytest.mark.skipif(
    not MANIFEST.is_file(),
    reason="web/dist/ported.json is absent: run npm run build in web/ to create it",
)
@pytest.mark.parametrize("path", PORTED_SAMPLES)
def test_ported_path_matches_in_python(path: str) -> None:
    assert is_ported(path, load_patterns(DIST_DIR))


@pytest.mark.skipif(
    not MANIFEST.is_file(),
    reason="web/dist/ported.json is absent: run npm run build in web/ to create it",
)
@pytest.mark.parametrize("path", UNPORTED_SAMPLES)
def test_unported_path_does_not_match_in_python(path: str) -> None:
    assert not is_ported(path, load_patterns(DIST_DIR))
