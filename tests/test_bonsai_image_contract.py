import pytest

from agent.bonsai_image_contract import (
    BonsaiImageContractError,
    BonsaiImageRequest,
)
from agent.image_task import ImageTaskContractError, ImageTaskSpec


def task(**overrides):
    values = {
        "task_id": "bonsai-contract-001",
        "operation": "text_to_image",
        "prompt": "A red fox in fresh snow",
    }
    values.update(overrides)
    return ImageTaskSpec(**values)


def test_bonsai_profile_applies_its_own_default_steps_and_preserves_task_identity():
    spec = task(width=256, height=256, seed=7)
    request = BonsaiImageRequest.from_task(spec, prompt_token_count=12)
    assert request.task_id == spec.task_id
    assert request.task_sha256 == spec.sha256()
    assert request.steps == 4
    assert request.seed == 7
    assert request.width == request.height == 256
    assert request.prompt_token_count == 12
    assert request.MODEL_LICENSE == "Apache-2.0"
    assert request.RUNTIME == "LiteRT CompiledModel / CPU / XNNPACK"


def test_bonsai_profile_preserves_explicit_steps_and_supports_512_resolution():
    spec = task(steps=8, width=512, height=512)
    request = BonsaiImageRequest.from_task(spec, prompt_token_count=244)
    assert request.steps == 8
    assert request.width == request.height == 512


@pytest.mark.parametrize(
    "overrides",
    [
        {"operation": "image_to_image", "source_asset_id": "source-001"},
        {"negative_prompt": "blurry"},
        {"guidance_scale": 3.0},
        {"operation": "image_to_image", "source_asset_id": "source-002", "strength": 0.5},
        {"backend_preference": "mnn"},
        {"backend_preference": "remote"},
        {"width": 256, "height": 512},
        {"width": 1024, "height": 1024},
        {"reference_asset_ids": ["reference-001"]},
    ],
)
def test_bonsai_profile_rejects_unsupported_task_features(overrides):
    spec = task(**overrides)
    with pytest.raises(BonsaiImageContractError):
        BonsaiImageRequest.from_task(spec, prompt_token_count=12)


@pytest.mark.parametrize("token_count", [0, 245, -1, True, 1.5, "12", None])
def test_bonsai_profile_rejects_invalid_or_overlong_token_counts(token_count):
    with pytest.raises(BonsaiImageContractError, match="prompt_token_count"):
        BonsaiImageRequest.from_task(task(), prompt_token_count=token_count)


@pytest.mark.parametrize("steps", [0, 101, True, 1.5, "4"])
def test_bonsai_profile_rejects_invalid_step_counts(steps):
    with pytest.raises((BonsaiImageContractError, ImageTaskContractError)):
        BonsaiImageRequest.from_task(task(steps=steps), prompt_token_count=12)


def test_bonsai_profile_does_not_treat_character_count_as_token_count():
    spec = task(prompt="x" * 1000)
    with pytest.raises(BonsaiImageContractError, match="prompt_token_count"):
        BonsaiImageRequest.from_task(spec, prompt_token_count=245)
