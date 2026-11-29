from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from agent.cpu_path_tracer import SceneSpec
from agent.image_task import ImageTaskSpec
from agent.visual_backend_selector import VisualBackendSelector
from agent.capability_manifest import CapabilityManifest


class FakeManifest:
    valid = True

    def __init__(self, capability):
        self.capability = capability

    def get(self, capability_id):
        if capability_id != "image.cpu_path_trace":
            return None
        return deepcopy(self.capability)


def capability(**overrides):
    value = {
        "enabled": True,
        "risk": "local_compute",
        "maturity_state": "tested_integration",
        "validation": {
            "contract_tested": True,
            "runtime_binding_tested": True,
            "runtime_bound": True,
            "operationally_verified": True,
            "real_world_validation": True,
        },
        "metadata": {"runtime_binding": "bound"},
        "availability": {
            "status": "available",
            "evidence_timestamp": "2026-11-24T00:00:00+00:00",
            "max_age_seconds": 300,
        },
    }
    value.update(overrides)
    return value


def task():
    scene = SceneSpec.default()
    return ImageTaskSpec(
        task_id="selector-task-001",
        operation="path_trace",
        scene_id=scene.scene_id,
        scene_spec_sha256=scene.sha256(),
        width=32,
        height=24,
        backend_preference="auto",
    )


def test_selects_only_capability_with_complete_fresh_validation_evidence():
    now = datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    selector = VisualBackendSelector(FakeManifest(capability()))
    result = selector.select(task(), now=now)
    assert result["status"] == "selected"
    assert result["capability_id"] == "image.cpu_path_trace"
    assert result["backend_selected"] == "cpu.pathtracer"
    assert result["execution_performed"] is False


def test_disabled_capability_is_never_selected_even_when_other_evidence_is_valid():
    now = datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    selector = VisualBackendSelector(FakeManifest(capability(enabled=False)))
    result = selector.select(task(), now=now)
    assert result["status"] == "blocked"
    assert "capability_disabled" in result["reasons"]
    assert result["backend_selected"] is None


def test_incomplete_validation_and_runtime_binding_block_selection():
    now = datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    data = capability(
        validation={"contract_tested": True},
        metadata={"runtime_binding": "implemented_unvalidated"},
    )
    result = VisualBackendSelector(FakeManifest(data)).select(task(), now=now)
    assert result["status"] == "blocked"
    assert "backend_validation_incomplete" in result["reasons"]
    assert "backend_runtime_binding_not_confirmed" in result["reasons"]


def test_stale_availability_evidence_blocks_selection():
    now = datetime(2026, 11, 24, 0, 10, tzinfo=timezone.utc)
    selector = VisualBackendSelector(FakeManifest(capability()))
    result = selector.select(task(), now=now)
    assert result["status"] == "blocked"
    assert "backend_availability_evidence_stale" in result["reasons"]


def test_invalid_manifest_and_missing_capability_block_selection():
    class InvalidManifest:
        valid = False

        def get(self, capability_id):
            return None

    invalid = VisualBackendSelector(InvalidManifest()).select(task())
    assert invalid["reason"] == "capability_manifest_invalid"
    missing = VisualBackendSelector(FakeManifest(None)).select(task())
    assert missing["reason"] == "backend_capability_missing"


def test_procedural_render_is_not_selected_until_executor_support_exists():
    scene = SceneSpec.default()
    spec = ImageTaskSpec(
        task_id="procedural-request-001",
        operation="procedural_render",
        scene_id=scene.scene_id,
        scene_spec_sha256=scene.sha256(),
        width=32,
        height=24,
        backend_preference="procedural",
    )
    result = VisualBackendSelector(FakeManifest(capability())).select(
        spec, now=datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "no_compatible_backend_registered"
    assert result["backend_selected"] is None
    assert result["execution_performed"] is False


def test_unregistered_neural_operation_is_not_fallback_to_cpu_pathtracer():
    spec = ImageTaskSpec(
        task_id="neural-task-001",
        operation="text_to_image",
        prompt="A blue mountain",
    )
    selector = VisualBackendSelector(FakeManifest(capability()))
    result = selector.select(spec)
    assert result["status"] == "blocked"
    assert result["reason"] == "no_compatible_backend_registered"
    assert result["backend_selected"] is None



def test_repository_visual_capabilities_remain_disabled_until_real_validation():
    manifest_path = Path(__file__).resolve().parents[1] / "config" / "capability_manifest.json"
    manifest = CapabilityManifest(manifest_path)
    assert manifest.valid is True
    result = VisualBackendSelector(manifest).select(task())
    assert result["status"] == "blocked"
    assert "capability_disabled" in result["reasons"]
    assert "backend_validation_incomplete" in result["reasons"]



def test_selector_rejects_naive_or_non_datetime_clock_input():
    selector = VisualBackendSelector(FakeManifest(capability()))
    for invalid_now in (datetime(2026, 11, 24, 0, 2), "2026-11-24T00:02:00Z", 123):
        try:
            selector.select(task(), now=invalid_now)
        except ValueError as exc:
            assert "datetime com timezone válido" in str(exc)
        else:
            raise AssertionError("invalid clock input was accepted")



def test_future_availability_evidence_is_rejected():
    now = datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    future = capability(availability={
        "status": "available",
        "evidence_timestamp": "2026-11-24T00:03:00+00:00",
        "max_age_seconds": 300,
    })
    result = VisualBackendSelector(FakeManifest(future)).select(task(), now=now)
    assert result["status"] == "blocked"
    assert "backend_availability_evidence_stale" in result["reasons"]


def test_unavailable_backend_is_not_selected_even_with_recent_timestamp():
    now = datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    unavailable = capability(availability={
        "status": "unavailable",
        "evidence_timestamp": "2026-11-24T00:01:00+00:00",
        "max_age_seconds": 300,
    })
    result = VisualBackendSelector(FakeManifest(unavailable)).select(task(), now=now)
    assert result["status"] == "blocked"
    assert "backend_availability_not_confirmed" in result["reasons"]


def test_explicit_backend_preference_cannot_be_silently_overridden():
    scene = SceneSpec.default()
    spec = ImageTaskSpec(
        task_id="selector-task-explicit",
        operation="path_trace",
        scene_id=scene.scene_id,
        scene_spec_sha256=scene.sha256(),
        backend_preference="procedural",
    )
    result = VisualBackendSelector(FakeManifest(capability())).select(
        spec, now=datetime(2026, 11, 24, 0, 2, tzinfo=timezone.utc)
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "no_compatible_backend_registered"
    assert result["backend_selected"] is None
