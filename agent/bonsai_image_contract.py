"""Backend-specific request contract for the Bonsai Image 4B LiteRT pipeline.

This module validates request compatibility only. It does not download models,
load LiteRT graphs, reserve resources, or execute inference.
"""
from __future__ import annotations

from dataclasses import dataclass

from .image_task import ImageTaskSpec


class BonsaiImageContractError(ValueError):
    """A generic image task cannot be represented by the Bonsai pipeline."""


@dataclass(frozen=True)
class BonsaiImageRequest:
    task_id: str
    task_sha256: str
    prompt: str
    prompt_token_count: int
    width: int
    height: int
    steps: int
    seed: int
    output_mime_type: str

    MODEL_ID = "litert-community/Bonsai-Image-ternary-4B"
    MODEL_LICENSE = "Apache-2.0"
    RUNTIME = "LiteRT CompiledModel / CPU / XNNPACK"
    DEFAULT_STEPS = 4
    MAX_PROMPT_TOKENS = 244
    SUPPORTED_RESOLUTIONS = frozenset({256, 512})
    MAX_STEPS = ImageTaskSpec.MAX_STEPS

    @classmethod
    def from_task(
        cls,
        spec: ImageTaskSpec,
        *,
        prompt_token_count: int,
    ) -> "BonsaiImageRequest":
        """Validate a text-to-image task after exact Qwen3 tokenization.

        prompt_token_count must be computed by the matching Bonsai Qwen3
        tokenizer, including the same chat-template boundary behavior as the
        reference implementation. Character count is not an acceptable proxy.
        """
        if not isinstance(spec, ImageTaskSpec):
            raise BonsaiImageContractError("spec deve ser um ImageTaskSpec validado.")
        if spec.operation != "text_to_image":
            raise BonsaiImageContractError("Bonsai Image 4B aceita apenas text_to_image neste contrato.")
        if spec.backend_preference not in {"auto", "litert"}:
            raise BonsaiImageContractError("backend_preference incompatível com LiteRT Bonsai.")
        if spec.negative_prompt is not None:
            raise BonsaiImageContractError("Bonsai não declara suporte a negative_prompt.")
        if spec.source_asset_id is not None or spec.reference_asset_ids or spec.mask_asset_id is not None:
            raise BonsaiImageContractError("Este perfil Bonsai não aceita assets de entrada.")
        if spec.guidance_scale is not None or spec.strength is not None:
            raise BonsaiImageContractError("Bonsai não declara guidance_scale nem strength neste perfil.")
        if spec.output_mime_type != "image/png":
            raise BonsaiImageContractError("Bonsai produz somente image/png.")
        if (
            spec.width != spec.height
            or spec.width not in cls.SUPPORTED_RESOLUTIONS
        ):
            raise BonsaiImageContractError("Bonsai aceita somente imagens quadradas 256x256 ou 512x512.")
        if (
            isinstance(prompt_token_count, bool)
            or not isinstance(prompt_token_count, int)
            or not 1 <= prompt_token_count <= cls.MAX_PROMPT_TOKENS
        ):
            raise BonsaiImageContractError(
                f"prompt_token_count deve estar entre 1 e {cls.MAX_PROMPT_TOKENS}."
            )
        steps = cls.DEFAULT_STEPS if spec.steps is None else spec.steps
        if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= cls.MAX_STEPS:
            raise BonsaiImageContractError(f"steps deve estar entre 1 e {cls.MAX_STEPS}.")
        return cls(
            task_id=spec.task_id,
            task_sha256=spec.sha256(),
            prompt=spec.prompt or "",
            prompt_token_count=prompt_token_count,
            width=spec.width,
            height=spec.height,
            steps=steps,
            seed=spec.seed,
            output_mime_type=spec.output_mime_type,
        )
