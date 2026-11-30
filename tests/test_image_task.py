import copy
import pytest

from agent.image_task import ImageTaskContractError, ImageTaskSpec, VisualResourceBudget


def task(operation="text_to_image", **overrides):
    values = {"task_id": "visual-001", "operation": operation, **overrides}
    if operation in {"image_to_image", "inpainting", "outpainting", "variation", "refinement"}:
        values.setdefault("source_asset_id", "source-001")
    if operation in {"image_to_image", "inpainting", "outpainting", "refinement"}:
        values.setdefault("prompt", "transformar imagem")
    if operation == "inpainting":
        values.setdefault("mask_asset_id", "mask-001")
    if operation in {"scene_composition", "procedural_render", "path_trace"}:
        values.setdefault("scene_id", "scene-001")
        values.setdefault("scene_spec_sha256", "a" * 64)
        if operation == "scene_composition":
            values.setdefault("prompt", "compor cena")
    return ImageTaskSpec(**values)


def test_text_to_image_requires_and_normalizes_prompt():
    with pytest.raises(ImageTaskContractError, match="prompt"):
        task()
    spec = task(prompt="  uma cena noturna  ")
    assert spec.prompt == "uma cena noturna"
    assert spec.steps is None
    assert spec.guidance_scale is None
    assert spec.strength is None


@pytest.mark.parametrize(
    ("operation", "kwargs"),
    [
        ("image_to_image", {"source_asset_id": "source-001"}),
        ("inpainting", {"source_asset_id": "source-001", "mask_asset_id": "mask-001"}),
        ("outpainting", {"source_asset_id": "source-001"}),
        ("variation", {"source_asset_id": "source-001"}),
        ("refinement", {"source_asset_id": "source-001", "prompt": "refinar detalhes"}),
    ],
)
def test_source_operations_accept_explicit_input_assets(operation, kwargs):
    spec = task(operation, **kwargs)
    assert spec.source_asset_id == "source-001"
    assert spec.strength is None
    assert spec.steps is None
    assert spec.guidance_scale is None
    assert spec.input_asset_ids[0] == "source-001"


def test_inpainting_requires_mask_asset():
    with pytest.raises(ImageTaskContractError, match="mask_asset_id"):
        ImageTaskSpec(task_id="visual-001", operation="inpainting", source_asset_id="source-001", prompt="editar")


def test_source_operations_require_source_and_non_source_rejects_it():
    with pytest.raises(ImageTaskContractError, match="source_asset_id"):
        ImageTaskSpec(task_id="visual-002", operation="image_to_image", prompt="editar")
    with pytest.raises(ImageTaskContractError, match="não aceita source_asset_id"):
        task(prompt="paisagem", source_asset_id="source-001")


def test_reference_assets_are_bounded_unique_and_ordered():
    spec = task(prompt="personagem", reference_asset_ids=["ref-a", "ref-b"])
    assert spec.reference_asset_ids == ("ref-a", "ref-b")
    assert spec.input_asset_ids == ("ref-a", "ref-b")
    with pytest.raises(ImageTaskContractError, match="duplicatas"):
        task(prompt="personagem", reference_asset_ids=["ref-a", "ref-a"])
    with pytest.raises(ImageTaskContractError, match="no máximo"):
        task(prompt="personagem", reference_asset_ids=[f"ref-{i}" for i in range(9)])


def test_source_mask_and_reference_ids_must_not_collide():
    with pytest.raises(ImageTaskContractError, match="IDs distintos"):
        task("inpainting", source_asset_id="same", mask_asset_id="same", prompt="retirar objeto")


def test_masks_are_only_valid_for_mask_operations():
    with pytest.raises(ImageTaskContractError, match="mask_asset_id"):
        task(prompt="paisagem", mask_asset_id="mask-001")


@pytest.mark.parametrize("operation", ["scene_composition", "procedural_render", "path_trace"])
def test_scene_operations_require_scene_identity_and_hash(operation):
    spec = task(operation)
    assert spec.scene_id == "scene-001"
    assert spec.scene_spec_sha256 == "a" * 64


def test_scene_hash_is_normalized_and_must_be_sha256():
    spec = task("path_trace", scene_id="scene-1", scene_spec_sha256="A" * 64)
    assert spec.scene_spec_sha256 == "a" * 64
    with pytest.raises(ImageTaskContractError, match="64 dígitos"):
        task("path_trace", scene_id="scene-1", scene_spec_sha256="bad")


def test_non_scene_operation_rejects_scene_identity():
    with pytest.raises(ImageTaskContractError, match="só são válidos"):
        task(prompt="paisagem", scene_id="scene-1", scene_spec_sha256="a" * 64)


@pytest.mark.parametrize(
    "overrides",
    [
        {"width": 0}, {"height": 4097}, {"width": True},
        {"height": 1.5}, {"width": 4096, "height": 4097},
    ],
)
def test_dimensions_are_strictly_bounded(overrides):
    with pytest.raises(ImageTaskContractError):
        task(prompt="teste", **overrides)


def test_maximum_supported_pixel_count_is_accepted():
    spec = task(prompt="large", width=4096, height=4096)
    assert spec.width * spec.height == ImageTaskSpec.MAX_PIXELS


@pytest.mark.parametrize("seed", [-1, True, 2**63])
def test_seed_rejects_invalid_values(seed):
    with pytest.raises(ImageTaskContractError, match="seed"):
        task(prompt="teste", seed=seed)


def test_neural_parameters_are_bounded_and_finite():
    for value in [0, 101, True, 1.2]:
        with pytest.raises(ImageTaskContractError, match="steps"):
            task(prompt="teste", steps=value)
    for value in [float("nan"), float("inf"), -0.1, 30.1, True]:
        with pytest.raises(ImageTaskContractError, match="guidance_scale"):
            task(prompt="teste", guidance_scale=value)


def test_strength_is_only_valid_for_source_based_operations():
    assert task("image_to_image", strength=0.35).strength == 0.35
    for value in [-0.1, 1.1, float("nan"), True]:
        with pytest.raises(ImageTaskContractError, match="strength"):
            task("image_to_image", strength=value)
    with pytest.raises(ImageTaskContractError, match="strength"):
        task(prompt="create", strength=0.5)


def test_scene_operations_reject_diffusion_only_parameters():
    with pytest.raises(ImageTaskContractError, match="não se aplicam"):
        task("path_trace", steps=10)


def test_backend_preference_is_not_an_authorization_grant():
    spec = task(prompt="teste", backend_preference="remote")
    assert spec.backend_preference == "remote"
    assert spec.to_dict()["backend_preference"] == "remote"


def test_backend_and_output_mime_types_reject_wrong_types():
    with pytest.raises(ImageTaskContractError, match="backend_preference"):
        task(prompt="teste", backend_preference=["remote"])
    with pytest.raises(ImageTaskContractError, match="image/png"):
        task(prompt="teste", output_mime_type="image/jpeg")
    with pytest.raises(ImageTaskContractError, match="image/png"):
        task(prompt="teste", output_mime_type=["image/png"])


def test_prompt_and_negative_prompt_are_bounded_and_operation_specific():
    with pytest.raises(ImageTaskContractError, match="prompt"):
        task(prompt="  ")
    with pytest.raises(ImageTaskContractError, match="prompt"):
        task(prompt="x" * (ImageTaskSpec.MAX_PROMPT_CHARS + 1))
    with pytest.raises(ImageTaskContractError, match="negative_prompt"):
        task(prompt="teste", negative_prompt="x" * (ImageTaskSpec.MAX_NEGATIVE_PROMPT_CHARS + 1))
    with pytest.raises(ImageTaskContractError, match="negative_prompt"):
        task("path_trace", negative_prompt="no blur")


def test_resource_budget_rejects_boolean_and_unbounded_values():
    for field, value in [
        ("max_runtime_seconds", True), ("max_runtime_seconds", 7201),
        ("max_peak_memory_mb", 63), ("max_peak_memory_mb", 16 * 1024 + 1),
        ("max_output_bytes", 1023), ("max_output_bytes", 128 * 1024 * 1024 + 1),
    ]:
        with pytest.raises(ImageTaskContractError):
            VisualResourceBudget(**{field: value})


def test_resource_budget_mapping_rejects_unknown_fields_and_null():
    with pytest.raises(ImageTaskContractError, match="desconhecidos"):
        VisualResourceBudget.from_mapping({"max_runtime_seconds": 10, "network": True})
    with pytest.raises(ImageTaskContractError):
        ImageTaskSpec.from_mapping({
            "schema": ImageTaskSpec.SCHEMA, "task_id": "visual-001",
            "operation": "text_to_image", "prompt": "teste", "resource_budget": None,
        })


def test_mapping_round_trip_and_canonical_hash_are_stable():
    original = task(
        "image_to_image", prompt="transformar", reference_asset_ids=["ref-1"],
        resource_budget=VisualResourceBudget(max_runtime_seconds=120, max_peak_memory_mb=1024),
    )
    payload = original.to_dict()
    restored = ImageTaskSpec.from_mapping(copy.deepcopy(payload))
    assert restored == original
    assert restored.to_dict() == payload
    assert restored.sha256() == original.sha256()
    changed = ImageTaskSpec.from_mapping({**payload, "seed": 8})
    assert changed.sha256() != original.sha256()


def test_mapping_rejects_unknown_fields_and_schema_versions():
    payload = task(prompt="teste").to_dict()
    with pytest.raises(ImageTaskContractError, match="Campos desconhecidos"):
        ImageTaskSpec.from_mapping({**payload, "execute_shell": True})
    with pytest.raises(ImageTaskContractError, match="Schema incompatível"):
        ImageTaskSpec.from_mapping({**payload, "schema": "mahoraga.image_task.v99"})


def test_mapping_requires_task_and_operation():
    for payload in [
        {"schema": ImageTaskSpec.SCHEMA, "operation": "text_to_image", "prompt": "x"},
        {"schema": ImageTaskSpec.SCHEMA, "task_id": "visual-1"},
    ]:
        with pytest.raises(ImageTaskContractError):
            ImageTaskSpec.from_mapping(payload)


def test_direct_constructor_rejects_unhashable_operation_and_wrong_reference_container():
    with pytest.raises(ImageTaskContractError, match="operation"):
        ImageTaskSpec(task_id="visual-1", operation=["text_to_image"])
    with pytest.raises(ImageTaskContractError, match="reference_asset_ids"):
        task(prompt="teste", reference_asset_ids="not-a-list")


def test_non_visual_or_execution_fields_cannot_be_smuggled_into_contract():
    payload = task(prompt="teste").to_dict()
    payload["shell_command"] = "id"
    with pytest.raises(ImageTaskContractError):
        ImageTaskSpec.from_mapping(payload)



def test_neural_parameters_remain_unset_until_backend_profile_supplies_defaults():
    text_task = task(prompt="A mountain at dusk")
    image_task = task("image_to_image", prompt="make it cinematic")
    assert text_task.steps is None
    assert text_task.guidance_scale is None
    assert image_task.steps is None
    assert image_task.guidance_scale is None
    assert image_task.strength is None


def test_explicit_neural_parameters_are_preserved_without_backend_defaulting():
    spec = task(
        prompt="A mountain at dusk",
        steps=4,
        guidance_scale=3.0,
    )
    assert spec.steps == 4
    assert spec.guidance_scale == 3.0
