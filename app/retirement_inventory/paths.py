"""Fixed locations used by the retirement inventory scanners."""

from pathlib import Path

REPO: Path = Path(__file__).resolve().parents[2]
APP: Path = REPO / "app"
WEB_SRC: Path = REPO / "web" / "src"
FRONT_SERVER: Path = REPO / "front_server"


def rel(p: Path) -> str:
    """Return the path relative to the repo root, with forward slashes."""
    p = Path(p)
    try:
        return p.resolve().relative_to(REPO).as_posix()
    except ValueError:
        # Outside the repo (for example a temporary test tree): keep the path as given.
        return p.as_posix()
