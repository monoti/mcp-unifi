"""What the release workflows install, they pin.

These jobs hold the identity that signs the image, and they run only on a
release tag, so nothing else would notice a download that went back to
"whatever is newest".
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def _jobs(workflow: str) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    return dict(data["jobs"])


def test_the_desktop_bundle_is_built_from_the_hash_locked_requirements() -> None:
    steps = _jobs("release.yml")["publish"]["steps"]
    script = next(step["run"] for step in steps if step.get("name") == "Build .dxt bundle")
    assert "python scripts/build_dxt.py dist/dxt" in script
    assert "pip install" not in script
    builder = (REPO_ROOT / "scripts" / "build_dxt.py").read_text(encoding="utf-8")
    for lock in ("requirements-build.lock", "requirements.lock"):
        assert re.search(rf'"--require-hashes",.*?"{re.escape(lock)}"', builder, re.S), lock
    assert '"--no-deps"' in builder


def test_a_release_runs_the_full_ci_first() -> None:
    jobs = _jobs("release.yml")
    assert jobs["verify"]["uses"] == "./.github/workflows/ci.yml"
    assert jobs["publish"]["needs"] == "verify"


def test_registry_publication_stays_disabled_in_this_fork() -> None:
    """Enabling it needs fork credentials and a checksum-pinned publisher."""
    jobs = _jobs("publish-mcp.yml")
    assert list(jobs) == ["publication-disabled"]
    assert [step["run"].split()[0] for step in jobs["publication-disabled"]["steps"]] == ["echo"]
