"""Guard workflow branch filters for stacked pull requests."""

from fnmatch import fnmatchcase
from pathlib import Path
import re


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PHYSICS_WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "physics-tests.yml"
if not PHYSICS_WORKFLOW.exists():
    # Public validation snapshots keep the private CI contract as inert test data.
    PHYSICS_WORKFLOW = REPOSITORY_ROOT / "tests" / "fixtures" / "physics-tests.yml"

WORKFLOWS = (
    PHYSICS_WORKFLOW,
    REPOSITORY_ROOT / ".github" / "workflows" / "core-regression.yml",
    REPOSITORY_ROOT / ".github" / "workflows" / "android-runtime-tests.yml",
)
ACTIVE_STACKED_BASES = (
    "feat/visual-document-model-20261125-rebased",
    "consolidation/multi-chat-integration-20261128",
)


def _pull_request_branch_patterns(workflow_path: Path) -> tuple[str, ...]:
    source = workflow_path.read_text(encoding="utf-8")
    section = re.search(
        r"(?ms)^  pull_request:\s*\n(?P<body>.*?)(?=^[A-Za-z_][A-Za-z0-9_-]*:|\Z)",
        source,
    )
    assert section is not None, f"pull_request block missing in {workflow_path.name}"
    branches = re.search(
        r"(?m)^    branches:\s*\[(?P<items>[^\]]*)\]",
        section.group("body"),
    )
    assert branches is not None, f"inline pull_request.branches missing in {workflow_path.name}"
    return tuple(
        item.strip().strip("\"'")
        for item in branches.group("items").split(",")
        if item.strip()
    )


def test_active_stacked_and_consolidation_bases_are_covered_by_ci_workflows():
    for workflow_path in WORKFLOWS:
        patterns = _pull_request_branch_patterns(workflow_path)
        for base_branch in ACTIVE_STACKED_BASES:
            assert any(fnmatchcase(base_branch, pattern) for pattern in patterns), (
                f"{workflow_path.name} will not run for pull requests targeting "
                f"{base_branch!r}; pull_request.branches filters the base branch"
            )
