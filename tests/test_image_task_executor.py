import pytest

from agent.cpu_path_tracer import SceneSpec
from agent.image_generation import ImageGenerationEngine, ImageGenerationError
from agent.image_task import ImageTaskSpec, VisualResourceBudget
from agent.image_task_executor import (
    ImageTaskExecutionError,
    ProceduralImageTaskExecutor,
)


def make_task(scene, **overrides):
    values = {
        "task_id": "pathtrace-001",
        "operation": "path_trace",
        "scene_id": scene.scene_id,
        "scene_spec_sha256": scene.sha256(),
        "width": 32,
        "height": 24,
        "seed": 17,
        "backend_preference": "cpu.pathtracer",
        "resource_budget": VisualResourceBudget(
            max_runtime_seconds=20,
            max_peak_memory_mb=128,
            max_output_bytes=1024 * 1024,
        ),
    }
    values.update(overrides)
    return ImageTaskSpec(**values)


class Admission:
    def __init__(self, allowed=True, release_result=None):
        self.allowed = allowed
        self.release_result = release_result or {
            "released": True,
            "reason": "reservation_released",
        }
        self.requests = []
        self.releases = []

    def reserve(self, request, runtime_context=None):
        self.requests.append((request, runtime_context))
        if not self.allowed:
            return {"allowed": False, "reason": "resource_pause"}
        return {
            "allowed": True,
            "reservation": {"reservation_id": "lease-001", "proof": "opaque"},
        }

    def release(self, lease):
        self.releases.append(lease)
        return self.release_result


class SelectedSelector:
    def select(self, spec):
        return {
            "status": "selected",
            "reason": "test_backend_selected",
            "capability_id": "image.cpu_path_trace",
            "backend_selected": "cpu.pathtracer",
            "reasons": [],
            "execution_performed": False,
        }


def build_executor(tmp_path, admission=None, engine=None, selector=None):
    admission = admission or Admission()
    engine = engine or ImageGenerationEngine(tmp_path / "images")
    executor = ProceduralImageTaskExecutor(
        engine,
        admission.reserve,
        admission.release,
        backend_selector=selector or SelectedSelector(),
    )
    return executor, admission


def test_path_trace_executes_with_scene_provenance_and_shared_admission(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(scene)

    result = executor.execute(
        spec,
        scene,
        estimated_ram_mb=64,
        estimated_seconds=5,
        runtime_context={"app_foreground": True},
    )

    assert result["status"] == "completed"
    assert result["backend"] == "cpu.pathtracer"
    assert result["manifest_path"]
    assert result["manifest_integrity_verified"] is True
    assert result["lineage_manifest"]["visual_quality_assessed"] is False
    assert result["artifact_verification"]["manifest_schema_and_digest_verified"] is True
    assert result["artifact_verification"]["rgb_pixel_digest_verified"] is True
    assert result["visual_signal"]["measurement_scope"] == "low_level_pixel_signal_only"
    assert result["task_execution"]["task_id"] == spec.task_id
    assert result["task_execution"]["task_sha256"] == spec.sha256()
    assert result["task_execution"]["scene_spec_sha256"] == scene.sha256()
    assert result["task_execution"]["visual_quality_assessed"] is False
    assert result["task_execution"]["neural_model_used"] is False
    assert result["resource_admission"]["release"]["released"] is True
    assert admission.requests[0][0]["workload"] == "image_generation"
    assert admission.requests[0][0]["estimated_ram_mb"] == 64
    assert len(admission.releases) == 1


def test_executor_without_backend_selector_fails_closed_before_admission(tmp_path):
    scene = SceneSpec.default()
    admission = Admission()
    engine = ImageGenerationEngine(tmp_path / "images")
    executor = ProceduralImageTaskExecutor(
        engine,
        admission.reserve,
        admission.release,
    )

    result = executor.execute(
        make_task(scene),
        scene,
        estimated_ram_mb=64,
        estimated_seconds=5,
    )

    assert result["status"] == "backend_not_governed"
    assert result["reason"] == "backend_selector_required"
    assert admission.requests == []
    assert admission.releases == []
    assert not (tmp_path / "images").exists()


def test_stored_render_verifier_rejects_manifest_tampering(tmp_path):
    scene = SceneSpec.default()
    executor, _ = build_executor(tmp_path)
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )
    manifest_path = result["manifest_path"]
    with open(manifest_path, "ab") as handle:
        handle.write(b" ")
    with pytest.raises(ImageGenerationError):
        executor.image_generation.verify_stored_render_artifact(
            result["asset_id"],
            manifest_path,
            expected_scene_sha256=scene.sha256(),
        )


@pytest.mark.parametrize(
    ("capability_id", "backend_selected", "reasons", "execution_performed"),
    [
        ("image.cpu_path_trace", "remote.neural", [], False),
        ("image.other_capability", "cpu.pathtracer", [], False),
        (None, "cpu.pathtracer", [], False),
        ("image.cpu_path_trace", None, [], False),
        ("image.cpu_path_trace", "cpu.pathtracer", ["capability_disabled"], False),
        ("image.cpu_path_trace", "cpu.pathtracer", None, False),
        ("image.cpu_path_trace", "cpu.pathtracer", [], True),
    ],
)
def test_executor_rejects_selector_contract_mismatch_before_admission(
    tmp_path, capability_id, backend_selected, reasons, execution_performed
):
    scene = SceneSpec.default()
    admission = Admission()

    class MismatchedSelector:
        def select(self, spec):
            return {
                "status": "selected",
                "reason": "test_selector_mismatch",
                "capability_id": capability_id,
                "backend_selected": backend_selected,
                "reasons": reasons,
                "execution_performed": execution_performed,
            }

    executor = ProceduralImageTaskExecutor(
        ImageGenerationEngine(tmp_path / "images"),
        admission.reserve,
        admission.release,
        backend_selector=MismatchedSelector(),
    )
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )

    assert result["status"] == "backend_not_governed"
    assert result["reason"] == "backend_selection_mismatch"
    assert admission.requests == []
    assert admission.releases == []
    assert not (tmp_path / "images").exists()


def test_executor_honors_backend_selector_before_resource_admission(tmp_path):
    scene = SceneSpec.default()
    admission = Admission()

    class BlockedSelector:
        def select(self, spec):
            return {
                "status": "blocked",
                "reason": "capability_disabled",
                "backend_selected": None,
                "execution_performed": False,
            }

    executor = ProceduralImageTaskExecutor(
        ImageGenerationEngine(tmp_path / "images"),
        admission.reserve,
        admission.release,
        backend_selector=BlockedSelector(),
    )
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "backend_not_governed"
    assert result["reason"] == "capability_disabled"
    assert admission.requests == []


def test_mapping_contract_is_validated_before_admission(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    result = executor.execute(
        make_task(scene).to_dict(),
        scene.to_dict(),
        estimated_ram_mb=64,
        estimated_seconds=5,
    )
    assert result["status"] == "completed"
    assert len(admission.requests) == 1


def test_scene_identity_and_hash_must_match_task_contract(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(scene, scene_spec_sha256="0" * 64)

    with pytest.raises(ImageTaskExecutionError, match="sha256"):
        executor.execute(
            spec, scene, estimated_ram_mb=64, estimated_seconds=5
        )
    assert admission.requests == []


def test_neural_operation_is_not_misrouted_to_procedural_backend(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = ImageTaskSpec(
        task_id="neural-request-001",
        operation="text_to_image",
        prompt="A mountain landscape at sunrise",
    )
    result = executor.execute(
        spec, scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "unsupported_operation"
    assert result["execution_performed"] is False
    assert admission.requests == []


def test_procedural_render_is_rejected_before_resource_admission(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(
        scene,
        operation="procedural_render",
        backend_preference="procedural",
    )
    result = executor.execute(
        spec, scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "unsupported_operation"
    assert result["execution_performed"] is False
    assert admission.requests == []
    assert admission.releases == []
    assert not (tmp_path / "images").exists()


def test_unsupported_backend_preference_is_not_silently_overridden(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(scene, backend_preference="blender")
    result = executor.execute(
        spec, scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "unsupported_backend"
    assert admission.requests == []


def test_worst_case_output_bound_is_checked_independently(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(
        scene,
        resource_budget=VisualResourceBudget(
            max_runtime_seconds=20,
            max_peak_memory_mb=128,
            max_output_bytes=1024,
        ),
    )
    result = executor.execute(
        spec, scene, estimated_ram_mb=16, estimated_seconds=1
    )
    assert result["status"] == "deferred"
    assert result["reason"] == "worst_case_output_exceeds_image_task_budget"
    assert admission.requests == []


def test_cpu_backend_capability_limits_are_checked_before_reservation(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(scene, width=129, height=128)
    result = executor.execute(
        spec, scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "unsupported_dimensions"
    assert admission.requests == []


def test_declared_task_budget_and_output_bound_are_enforced_before_reservation(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    spec = make_task(
        scene,
        resource_budget=VisualResourceBudget(
            max_runtime_seconds=2,
            max_peak_memory_mb=64,
            max_output_bytes=1024,
        ),
    )
    result = executor.execute(
        spec, scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "deferred"
    assert result["reason"] == "caller_estimate_exceeds_image_task_budget"
    assert admission.requests == []


def test_resource_denial_does_not_execute_or_release_a_lease(tmp_path):
    scene = SceneSpec.default()
    admission = Admission(allowed=False)
    executor, _ = build_executor(tmp_path, admission)
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "deferred"
    assert result["reason"] == "resource_pause"
    assert admission.releases == []


def test_release_failure_is_reported_instead_of_claimed_as_success(tmp_path):
    scene = SceneSpec.default()
    admission = Admission(release_result={
        "released": False,
        "reason": "lease_expired",
    })
    executor, _ = build_executor(tmp_path, admission)
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )
    assert result["status"] == "completed_with_resource_warning"
    assert result["task_execution"]["status"] == "completed_and_verified_with_resource_warning"
    assert result["resource_admission"]["status"] == "admitted_release_unconfirmed"
    assert result["resource_admission"]["release"]["released"] is False
    assert result["resource_admission"]["release"]["reason"] == "lease_expired"


def test_invalid_resource_release_response_is_reported_as_unconfirmed(tmp_path):
    scene = SceneSpec.default()

    class InvalidReleaseAdmission(Admission):
        def release(self, lease):
            self.releases.append(lease)
            return "released"

    admission = InvalidReleaseAdmission()
    executor, _ = build_executor(tmp_path, admission)
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )

    assert result["status"] == "completed_with_resource_warning"
    assert result["resource_admission"]["status"] == "admitted_release_unconfirmed"
    assert result["resource_admission"]["release"] == {
        "released": False,
        "reason": "resource_release_result_invalid",
    }


def test_resource_release_exception_is_reported_as_unconfirmed(tmp_path):
    scene = SceneSpec.default()

    class RaisingReleaseAdmission(Admission):
        def release(self, lease):
            self.releases.append(lease)
            raise RuntimeError("release unavailable")

    admission = RaisingReleaseAdmission()
    executor, _ = build_executor(tmp_path, admission)
    result = executor.execute(
        make_task(scene), scene, estimated_ram_mb=64, estimated_seconds=5
    )

    assert result["status"] == "completed_with_resource_warning"
    assert result["resource_admission"]["status"] == "admitted_release_unconfirmed"
    assert result["resource_admission"]["release"] == {
        "released": False,
        "reason": "resource_release_callback_failed",
    }


def test_execution_error_preserves_unconfirmed_resource_release_evidence(tmp_path):
    scene = SceneSpec.default()
    admission = Admission(release_result={
        "released": False,
        "reason": "lease_expired",
    })
    engine = ImageGenerationEngine(tmp_path / "images")

    def fail_render(*args, **kwargs):
        raise ImageGenerationError("render failed before artifact commit")

    engine.generate_path_traced_with_catalog = fail_render
    executor, _ = build_executor(tmp_path, admission=admission, engine=engine)

    with pytest.raises(ImageGenerationError, match="render failed") as captured:
        executor.execute(
            make_task(scene),
            scene,
            estimated_ram_mb=64,
            estimated_seconds=5,
        )

    assert captured.value.resource_release == {
        "released": False,
        "reason": "lease_expired",
    }
    assert len(admission.releases) == 1


def test_execution_error_remains_primary_when_release_callback_raises(tmp_path):
    scene = SceneSpec.default()
    admission = Admission()
    engine = ImageGenerationEngine(tmp_path / "images")

    def fail_render(*args, **kwargs):
        raise ImageGenerationError("render failed")

    def fail_release(lease):
        admission.releases.append(lease)
        raise RuntimeError("release unavailable")

    engine.generate_path_traced_with_catalog = fail_render
    executor = ProceduralImageTaskExecutor(
        engine,
        admission.reserve,
        fail_release,
        backend_selector=SelectedSelector(),
    )

    with pytest.raises(ImageGenerationError, match="render failed") as captured:
        executor.execute(
            make_task(scene),
            scene,
            estimated_ram_mb=64,
            estimated_seconds=5,
        )

    assert captured.value.resource_release == {
        "released": False,
        "reason": "resource_release_callback_failed",
    }
    assert len(admission.releases) == 1


def test_admitted_response_without_lease_is_not_reported_as_clean_deferral(tmp_path):
    scene = SceneSpec.default()

    class MissingLeaseAdmission(Admission):
        def reserve(self, request, runtime_context=None):
            self.requests.append((request, runtime_context))
            return {
                "allowed": True,
                "reason": "shared_resource_capacity_reserved",
                "reservation": None,
            }

    admission = MissingLeaseAdmission()
    engine = ImageGenerationEngine(tmp_path / "images")
    executor, _ = build_executor(tmp_path, admission=admission, engine=engine)

    result = executor.execute(
        make_task(scene),
        scene,
        estimated_ram_mb=64,
        estimated_seconds=5,
    )

    assert result["status"] == "deferred_with_resource_warning"
    assert result["reason"] == "resource_lease_missing"
    assert result["execution_performed"] is False
    assert result["resource_admission"] == {
        "status": "admitted_lease_unavailable",
        "reservation_id": None,
        "release": {
            "released": False,
            "reason": "resource_lease_missing",
        },
    }
    assert admission.releases == []
    assert not (tmp_path / "images").exists()


def test_invalid_resource_estimates_are_rejected_before_admission(tmp_path):
    scene = SceneSpec.default()
    executor, admission = build_executor(tmp_path)
    with pytest.raises(ImageTaskExecutionError):
        executor.execute(
            make_task(scene), scene, estimated_ram_mb=float("nan"),
            estimated_seconds=5,
        )
    assert admission.requests == []


def _prepared_visual_task():
    from agent.visual_creation import (
        VisualDocumentSpec,
        VisualElementSpec,
        VisualLayerSpec,
    )
    from agent.visual_scene_compiler import compile_visual_image_task

    document = VisualDocumentSpec(
        document_id="scene.executor-provenance",
        title="Executor provenance",
        coordinate_space="3d",
        layers=(VisualLayerSpec("layer.main", "Main", 0),),
        elements=(
            VisualElementSpec(
                "camera.main", "camera", "layer.main",
                data={"origin": [0.0, 0.0, 5.0], "target": [0.0, 0.0, 0.0]},
            ),
            VisualElementSpec(
                "element.sphere", "shape", "layer.main",
                data={"primitive": "sphere", "radius": 0.8},
            ),
        ),
    )
    prepared = compile_visual_image_task(
        document,
        task_id="task.executor.provenance",
        width=32,
        height=24,
        resource_budget=VisualResourceBudget(
            max_runtime_seconds=20,
            max_peak_memory_mb=128,
            max_output_bytes=1024 * 1024,
        ),
    )
    assert prepared.status == "ready_for_governed_executor"
    return document, prepared


def test_executor_persists_and_reverifies_visual_document_provenance(tmp_path):
    document, prepared = _prepared_visual_task()
    engine = ImageGenerationEngine(tmp_path / "images")
    executor, admission = build_executor(tmp_path, engine=engine)

    result = executor.execute(
        prepared.task_spec,
        prepared.scene,
        estimated_ram_mb=64,
        estimated_seconds=5,
        visual_provenance=prepared.render_provenance(),
    )

    provenance = prepared.render_provenance().to_dict()
    assert result["status"] == "completed"
    assert result["lineage_manifest"]["schema"] == "mahoraga.image_render_manifest.v2"
    assert result["lineage_manifest"]["visual_document"] == provenance
    assert result["visual_document_provenance"] == provenance
    assert result["task_execution"]["visual_document_provenance"] == provenance
    assert result["task_execution"]["source_document_sha256"] == document.sha256()
    stored = engine.artifact_store.get_png(result["asset_id"])
    assert stored.asset.descriptor.source_ref == (
        f"mahoraga://visual-document/{document.sha256()}"
    )
    assert result["artifact_verification"]["manifest_schema_and_digest_verified"] is True
    assert len(admission.releases) == 1


def test_executor_rejects_visual_provenance_for_another_task_before_admission(tmp_path):
    from agent.visual_scene_compiler import VisualRenderProvenance

    _, prepared = _prepared_visual_task()
    original = prepared.render_provenance()
    mismatched = VisualRenderProvenance(
        source_document_sha256=original.source_document_sha256,
        scene_spec_sha256=original.scene_spec_sha256,
        task_id=original.task_id,
        task_sha256="f" * 64,
        element_bindings=original.element_bindings,
        skipped_hidden_element_ids=original.skipped_hidden_element_ids,
    )
    executor, admission = build_executor(tmp_path)

    with pytest.raises(ImageTaskExecutionError, match="não corresponde"):
        executor.execute(
            prepared.task_spec,
            prepared.scene,
            estimated_ram_mb=64,
            estimated_seconds=5,
            visual_provenance=mismatched,
        )

    assert admission.requests == []
    assert admission.releases == []
    assert not (tmp_path / "images").exists()


def test_stored_render_verifier_rejects_different_expected_visual_provenance(tmp_path):
    from agent.visual_scene_compiler import VisualRenderProvenance

    _, prepared = _prepared_visual_task()
    engine = ImageGenerationEngine(tmp_path / "images")
    executor, _ = build_executor(tmp_path, engine=engine)
    original = prepared.render_provenance()
    result = executor.execute(
        prepared.task_spec,
        prepared.scene,
        estimated_ram_mb=64,
        estimated_seconds=5,
        visual_provenance=original,
    )
    mismatched = VisualRenderProvenance(
        source_document_sha256=original.source_document_sha256,
        scene_spec_sha256=original.scene_spec_sha256,
        task_id=original.task_id,
        task_sha256=original.task_sha256,
        element_bindings=(("camera", "camera.main"),),
        skipped_hidden_element_ids=original.skipped_hidden_element_ids,
    )

    with pytest.raises(ImageGenerationError, match="diverge do registro esperado"):
        engine.verify_stored_render_artifact(
            result["asset_id"],
            result["manifest_path"],
            expected_scene_sha256=prepared.scene.sha256(),
            expected_visual_provenance=mismatched,
        )
