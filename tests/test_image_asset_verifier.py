import hashlib
import json
import struct
from io import BytesIO
from pathlib import Path
import zlib

import pytest

from agent.image_asset import ImageAssetDescriptor
from agent.cancellation import CancellationToken, OperationCancelled
from agent.cpu_path_tracer import CameraSpec, SceneSpec, SphereSpec, TextureBuffer
from agent.image_asset_verifier import (
    DecodedTextureAsset,
    ImageAssetVerificationError,
    ImageAssetVerifier,
    ImageTextureCatalog,
)
from agent.image_generation import ImageGenerationEngine, ImageGenerationError, ImageRenderManifestError, ProceduralImageBackend


def sample_png(width=12, height=8):
    pixels = bytes(
        channel
        for y in range(height)
        for x in range(width)
        for channel in (x * 7 % 256, y * 11 % 256, (x + y) * 13 % 256)
    )
    return ProceduralImageBackend._encode_png(width, height, pixels)


def png_with_rgb_dimensions(width, height):
    raw = b"".join(b"\x00" + bytes(width * 3) for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + ProceduralImageBackend._chunk(b"IHDR", header)
        + ProceduralImageBackend._chunk(b"IDAT", zlib.compress(raw))
        + ProceduralImageBackend._chunk(b"IEND", b"")
    )


def verify(png, **kwargs):
    defaults = {
        "asset_id": "incoming-001",
        "source_kind": "user_upload",
        "source_ref": "upload://session/incoming-001",
    }
    defaults.update(kwargs)
    return ImageAssetVerifier.verify_png_bytes(png, **defaults)


def descriptor_for(
    png,
    *,
    width=12,
    height=8,
    color_space="unknown",
    alpha_mode="unknown",
    mime_type="image/png",
    orientation_degrees=0,
    byte_size=None,
    content_sha256=None,
):
    return ImageAssetDescriptor(
        asset_id="descriptor-001",
        source_kind="user_upload",
        source_ref="content://host-supplied/not-opened",
        mime_type=mime_type,
        byte_size=len(png) if byte_size is None else byte_size,
        content_sha256=(
            hashlib.sha256(png).hexdigest()
            if content_sha256 is None else content_sha256
        ),
        width=width,
        height=height,
        orientation_degrees=orientation_degrees,
        color_space=color_space,
        alpha_mode=alpha_mode,
    )


def test_verifier_derives_integrity_and_dimensions_from_actual_png_bytes():
    png = sample_png(12, 8)

    result = verify(png)
    payload = result.to_dict()

    assert payload["descriptor"]["mime_type"] == "image/png"
    assert payload["descriptor"]["byte_size"] == len(png)
    assert payload["descriptor"]["content_sha256"] == hashlib.sha256(png).hexdigest()
    assert payload["descriptor"]["width"] == 12
    assert payload["descriptor"]["height"] == 8
    assert payload["verification"]["status"] == "verified"
    assert payload["verification"]["source_opened"] is False
    assert payload["verification"]["network_accessed"] is False
    assert payload["verification"]["license_verified"] is False
    assert payload["verification"]["visual_quality_assessed"] is False


def test_decoder_returns_exact_immutable_row_major_rgb8_pixels():
    width, height = 13, 6
    png = sample_png(width, height)

    decoded = ImageAssetVerifier.decode_png_rgb_bytes(
        png,
        asset_id="decoded-001",
        source_kind="user_upload",
        source_ref="upload://session/decoded-001",
    )

    expected = bytes(
        channel
        for y in range(height)
        for x in range(width)
        for channel in (x * 7 % 256, y * 11 % 256, (x + y) * 13 % 256)
    )
    assert decoded.rgb_pixels == expected
    assert isinstance(decoded.rgb_pixels, bytes)
    assert len(decoded.rgb_pixels) == width * height * 3
    report = decoded.to_dict()["decoded_pixels"]
    assert report["format"] == "RGB8"
    assert report["byte_size"] == len(expected)
    assert report["pixel_buffer_returned"] is True
    assert report["decoder_scope"] == "validated_png_filters_0_to_4"


def test_descriptor_stream_verification_returns_texture_without_closing_stream():
    png = sample_png(12, 8)
    descriptor = descriptor_for(png)
    stream = BytesIO(png)

    decoded = ImageAssetVerifier.verify_and_decode_png_stream(
        descriptor, stream, assumed_color_space="srgb", chunk_size=128
    )

    assert decoded.texture.width == 12
    assert stream.closed is False


def decoded_asset(asset_id="catalog-asset"):
    png = sample_png(12, 8)
    descriptor = ImageAssetDescriptor(
        asset_id=asset_id,
        source_kind="user_upload",
        source_ref=f"upload://{asset_id}",
        mime_type="image/png",
        byte_size=len(png),
        content_sha256=hashlib.sha256(png).hexdigest(),
        width=12,
        height=8,
        color_space="unknown",
        alpha_mode="opaque",
    )
    return ImageAssetVerifier.verify_and_decode_png(
        descriptor, png, assumed_color_space="srgb"
    )


def test_verified_asset_evidence_is_immutable_and_defensively_copied():
    png = sample_png(12, 8)
    descriptor = descriptor_for(png)
    decoded = ImageAssetVerifier.verify_and_decode_png(
        descriptor, png, assumed_color_space="srgb"
    )

    with pytest.raises(TypeError):
        decoded.asset.verification["status"] = "forged"
    with pytest.raises(TypeError):
        decoded.asset.verification["verification_scope"][0] = "forged"


def test_texture_catalog_accepts_only_verified_assets_and_resolves_scene_refs():
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )

    texture_map = catalog.resolve_for_scene(scene)

    assert texture_map == {decoded.asset.descriptor.asset_id: decoded.texture}
    assert catalog.total_bytes == 12 * 8 * 3
    assert catalog.to_dict()["verified_assets_only"] is True


def test_texture_catalog_rejects_duplicate_ids_and_unverified_assets():
    decoded = decoded_asset()
    with pytest.raises(ImageAssetVerificationError, match="duplicado"):
        ImageTextureCatalog((decoded, decoded))

    unverified = DecodedTextureAsset(
        asset=type(decoded.asset)(
            descriptor=decoded.asset.descriptor,
            verification={"status": "unverified"},
        ),
        texture=decoded.texture,
    )
    with pytest.raises(ImageAssetVerificationError, match="verificação completa"):
        ImageTextureCatalog((unverified,))


def test_verified_texture_catalog_renders_bounded_rgb8_with_reproducible_digest():
    decoded = decoded_asset()
    unused = decoded_asset("catalog-unused")
    catalog = ImageTextureCatalog((decoded, unused))
    textured_sphere = SphereSpec(
        center=(0, 0, 0),
        radius=1,
        albedo=(0.8, 0.8, 0.8),
        texture_pattern="image",
        texture_id=decoded.asset.descriptor.asset_id,
    )
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(textured_sphere,),
    )

    first = catalog.render_rgb(scene, 8, 8, seed=17, samples_per_pixel=1, max_depth=2)
    second = catalog.render_rgb(scene, 8, 8, seed=17, samples_per_pixel=1, max_depth=2)

    assert first.rgb_pixels == second.rgb_pixels
    assert first.sha256 == second.sha256 == hashlib.sha256(first.rgb_pixels).hexdigest()
    assert len(first.rgb_pixels) == 8 * 8 * 3
    assert first.texture_asset_ids == (decoded.asset.descriptor.asset_id,)
    assert first.to_dict()["pixels_persisted"] is False


def test_verified_texture_catalog_renderer_enforces_backend_budgets():
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )

    with pytest.raises(ImageAssetVerificationError, match="limites"):
        catalog.render_rgb(scene, 129, 1)


def test_image_generation_engine_stores_png_from_verified_texture_catalog(tmp_path):
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    textured_sphere = SphereSpec(
        center=(0, 0, 0),
        radius=1,
        albedo=(0.8, 0.8, 0.8),
        texture_pattern="image",
        texture_id=decoded.asset.descriptor.asset_id,
    )
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(textured_sphere,),
    )
    engine = ImageGenerationEngine(tmp_path / "artifacts")

    result = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog, seed=17, max_depth=2
    )
    png = Path(result["artifact_path"]).read_bytes()
    manifest_path = Path(result["manifest_path"])
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)

    assert result["status"] == "completed"
    assert result["texture_inputs_verified"] is True
    assert result["texture_asset_ids"] == [decoded.asset.descriptor.asset_id]
    assert result["artifact_integrity"]["content_integrity_verified"] is True
    assert result["png_validation"]["width"] == 8
    assert result["png_validation"]["height"] == 8
    assert hashlib.sha256(png).hexdigest() == result["sha256"]
    assert result["image_asset_descriptor"]["source_kind"] == "generated"
    assert result["visual_quality_validated"] is False
    assert result["manifest_integrity_verified"] is True
    assert hashlib.sha256(manifest_bytes).hexdigest() == result["manifest_sha256"]
    assert manifest["schema"] == "mahoraga.image_render_manifest.v1"
    assert manifest["input_assets"][0]["asset_id"] == decoded.asset.descriptor.asset_id
    assert manifest["input_assets"][0]["verification_status"] == "verified"
    assert manifest["input_assets"][0]["license_authenticated"] is False
    assert "source_ref" not in manifest["input_assets"][0]
    verified_pair = engine.verify_render_artifact(
        result["artifact_path"], result["manifest_path"]
    )
    assert verified_pair["status"] == "verified"
    assert verified_pair["verification"]["rgb_pixel_digest_verified"] is True
    assert verified_pair["verification"]["input_assets_reverified"] is False
    assert (
        verified_pair["verification"]["input_asset_verification_scope"]
        == "generation_time_only_metadata_recorded"
    )
    assert verified_pair["texture"].width == 8
    assert verified_pair["width"] == 8
    assert verified_pair["height"] == 8
    assert verified_pair["png_bytes"] == png
    assert verified_pair["visual_signal"]["measurement_scope"] == "low_level_pixel_signal_only"
    assert verified_pair["verification"]["visual_quality_assessed"] is False
    assert verified_pair["image_asset_descriptor"]["source_kind"] == "generated"
    reingested = ImageAssetVerifier.verify_and_decode_png(
        verified_pair["image_asset_descriptor"],
        verified_pair["png_bytes"],
        assumed_color_space="srgb",
    )
    assert reingested.asset.verification["sha256_verified"] is True
    assert reingested.texture.pixels == verified_pair["texture"].pixels
    repeated = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog, seed=17, max_depth=2
    )
    assert repeated["manifest_path"] == result["manifest_path"]
    assert repeated["manifest_sha256"] == result["manifest_sha256"]


def test_identical_png_from_different_texture_lineage_gets_distinct_manifests(tmp_path):
    first_asset = decoded_asset("lineage-a")
    second_asset = decoded_asset("lineage-b")
    engine = ImageGenerationEngine(tmp_path / "artifacts")

    def scene_for(asset_id):
        sphere = SphereSpec(
            center=(0, 0, 0),
            radius=1,
            albedo=(0.8, 0.8, 0.8),
            texture_pattern="image",
            texture_id=asset_id,
        )
        return SceneSpec(
            camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
            spheres=(sphere,),
        )

    first = engine.generate_path_traced_with_catalog(
        8, 8,
        scene=scene_for("lineage-a"),
        texture_catalog=ImageTextureCatalog((first_asset,)),
        seed=17,
        max_depth=2,
    )
    second = engine.generate_path_traced_with_catalog(
        8, 8,
        scene=scene_for("lineage-b"),
        texture_catalog=ImageTextureCatalog((second_asset,)),
        seed=17,
        max_depth=2,
    )

    assert first["sha256"] == second["sha256"]
    assert first["manifest_sha256"] != second["manifest_sha256"]
    assert first["manifest_path"] != second["manifest_path"]


def test_verified_render_comparison_reports_pixel_differences_not_quality(tmp_path):
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    catalog = ImageTextureCatalog(())
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    first = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog, seed=1
    )
    second = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog, seed=2
    )

    comparison = engine.compare_render_artifacts(
        first["artifact_path"], first["manifest_path"],
        second["artifact_path"], second["manifest_path"],
    )
    identical = engine.compare_render_artifacts(
        first["artifact_path"], first["manifest_path"],
        first["artifact_path"], first["manifest_path"],
    )

    assert comparison["status"] == "compared"
    assert comparison["identical_rgb_pixels"] is False
    assert comparison["mae_rgb"] > 0
    assert comparison["rmse_rgb"] > 0
    assert comparison["psnr_db"] is not None
    assert comparison["changed_pixel_fraction"] > 0
    assert comparison["first_visual_signal"]["measurement_scope"] == "low_level_pixel_signal_only"
    assert comparison["second_visual_signal"]["artistic_quality_assessed"] is False
    assert comparison["semantic_equivalence_assessed"] is False
    assert comparison["visual_quality_assessed"] is False
    assert identical["identical_rgb_pixels"] is True
    assert identical["mae_rgb"] == 0
    assert identical["psnr_db"] is None


def test_verified_render_comparison_rejects_different_dimensions(tmp_path):
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    catalog = ImageTextureCatalog(())
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    first = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog, seed=1
    )
    second = engine.generate_path_traced_with_catalog(
        9, 8, scene=scene, texture_catalog=catalog, seed=1
    )

    with pytest.raises(ImageGenerationError, match="mesmas dimensões"):
        engine.compare_render_artifacts(
            first["artifact_path"], first["manifest_path"],
            second["artifact_path"], second["manifest_path"],
        )


def test_render_artifact_verifier_rejects_manifest_digest_mismatch(tmp_path):
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    result = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog
    )
    manifest_path = Path(result["manifest_path"])
    manifest_path.write_bytes(manifest_path.read_bytes() + b" ")

    with pytest.raises(ImageGenerationError, match="SHA-256"):
        engine.verify_render_artifact(result["artifact_path"], manifest_path)


def test_render_artifact_verifier_rejects_duplicate_json_keys(tmp_path):
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    result = engine.generate_path_traced_with_catalog(
        8, 8, scene=scene, texture_catalog=catalog
    )
    image_path = Path(result["artifact_path"])
    duplicate_manifest = (
        b'{"schema":"mahoraga.image_render_manifest.v1",'
        b'"schema":"mahoraga.image_render_manifest.v1"}'
    )
    image_digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    manifest_digest = hashlib.sha256(duplicate_manifest).hexdigest()
    manifest_path = engine.artifact_root / (
        f"image-{image_digest[:24]}-{manifest_digest[:16]}.manifest.json"
    )
    manifest_path.write_bytes(duplicate_manifest)

    with pytest.raises(ImageGenerationError, match="chaves duplicadas"):
        engine.verify_render_artifact(image_path, manifest_path)


def test_render_artifact_verifier_rejects_paths_outside_artifact_root(tmp_path):
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    with pytest.raises(ImageGenerationError, match="diretamente em artifact_root"):
        engine.verify_render_artifact(
            tmp_path / "outside.png",
            tmp_path / "outside.manifest.json",
        )


def test_manifest_failure_reports_png_committed_but_manifest_not_committed(tmp_path, monkeypatch):
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    engine = ImageGenerationEngine(tmp_path / "artifacts")

    def fail_manifest(*args, **kwargs):
        raise ImageRenderManifestError(
            "simulated manifest write failure", manifest_committed=False
        )

    monkeypatch.setattr(engine, "_store_render_manifest", fail_manifest)
    with pytest.raises(ImageRenderManifestError) as captured:
        engine.generate_path_traced_with_catalog(
            8, 8, scene=scene, texture_catalog=catalog
        )

    assert captured.value.image_committed is True
    assert captured.value.manifest_committed is False
    blob_root = tmp_path / "artifacts" / "asset_store" / "blobs"
    assert len(list(blob_root.rglob("*.png"))) == 1


def test_image_generation_engine_rejects_untyped_texture_catalog(tmp_path):
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )

    with pytest.raises(ImageGenerationError, match="ImageTextureCatalog"):
        engine.generate_path_traced_with_catalog(
            8, 8, scene=scene, texture_catalog={}
        )
    assert not (tmp_path / "artifacts").exists()


def test_texture_catalog_rejects_missing_scene_texture_references():
    decoded = decoded_asset()
    catalog = ImageTextureCatalog((decoded,))
    scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(),
    )
    missing_sphere = SphereSpec(
        center=(0, 0, 0),
        radius=1,
        albedo=(1, 1, 1),
        texture_pattern="image",
        texture_id="missing-texture",
    )
    missing_scene = SceneSpec(
        camera=CameraSpec(origin=(0, 0, 3), target=(0, 0, 0)),
        spheres=(missing_sphere,),
    )
    with pytest.raises(ImageAssetVerificationError, match="não resolve"):
        catalog.resolve_for_scene(missing_scene)


def test_generated_image_descriptor_can_be_reverified_as_a_new_input_asset(tmp_path):
    engine = ImageGenerationEngine(tmp_path / "artifacts")
    generated = engine.generate_procedural(12, 8, seed=31)
    png = Path(generated["artifact_path"]).read_bytes()

    decoded = ImageAssetVerifier.verify_and_decode_png(
        generated["image_asset_descriptor"],
        png,
        assumed_color_space="srgb",
    )

    assert decoded.asset.descriptor.source_kind == "generated"
    assert decoded.asset.descriptor.content_sha256 == generated["sha256"]
    assert decoded.texture.width == 12
    assert decoded.texture.height == 8
    assert decoded.asset.verification["sha256_verified"] is True


def test_descriptor_verifier_checks_declared_bytes_and_returns_texture_buffer():
    png = sample_png(12, 8)
    descriptor = descriptor_for(png)

    decoded = ImageAssetVerifier.verify_and_decode_png(
        descriptor, png, assumed_color_space="srgb"
    )

    assert decoded.asset.descriptor == descriptor
    assert decoded.texture.width == 12
    assert decoded.texture.height == 8
    assert decoded.texture.channels == 3
    assert decoded.texture.pixels == bytes(
        channel
        for y in range(8)
        for x in range(12)
        for channel in (x * 7 % 256, y * 11 % 256, (x + y) * 13 % 256)
    )
    assert decoded.asset.verification["sha256_verified"] is True
    assert decoded.asset.verification["byte_size_verified"] is True
    assert decoded.asset.verification["source_ref_opened"] is False
    assert decoded.asset.verification["android_permission_requested"] is False
    report = decoded.to_dict()["decoded_pixels"]
    assert report["format"] == "RGB8"
    assert report["channels"] == 3
    assert report["pixel_buffer_returned"] is True


@pytest.mark.parametrize(
    "descriptor",
    [
        lambda png: descriptor_for(png, byte_size=len(png) + 1),
        lambda png: descriptor_for(png, content_sha256="0" * 64),
        lambda png: descriptor_for(png, width=99),
        lambda png: descriptor_for(png, mime_type="image/jpeg"),
        lambda png: descriptor_for(png, orientation_degrees=90),
        lambda png: descriptor_for(png, color_space="display_p3"),
        lambda png: descriptor_for(png, alpha_mode="straight"),
    ],
)
def test_descriptor_verifier_rejects_conflicting_asset_claims(descriptor):
    png = sample_png(12, 8)
    with pytest.raises(ImageAssetVerificationError):
        ImageAssetVerifier.verify_and_decode_png(
            descriptor(png), png, assumed_color_space="srgb"
        )


def test_descriptor_verifier_uses_png_srgb_chunk_when_descriptor_color_is_unknown():
    original = sample_png(12, 8)
    header = original[16:29]
    idat_offset = 8 + 25
    compressed_length = struct.unpack(">I", original[idat_offset:idat_offset + 4])[0]
    compressed = original[idat_offset + 8:idat_offset + 8 + compressed_length]
    png = (
        original[:8]
        + ProceduralImageBackend._chunk(b"IHDR", header)
        + ProceduralImageBackend._chunk(b"sRGB", bytes((0,)))
        + ProceduralImageBackend._chunk(b"IDAT", compressed)
        + ProceduralImageBackend._chunk(b"IEND", b"")
    )
    descriptor = descriptor_for(png, color_space="unknown")

    decoded = ImageAssetVerifier.verify_and_decode_png(descriptor, png)

    assert decoded.texture.color_space == "srgb"
    assert decoded.asset.verification["color_space_basis"] == "png_srgb_chunk"
    with pytest.raises(ImageAssetVerificationError, match="Suposição de cor diverge"):
        ImageAssetVerifier.verify_and_decode_png(
            descriptor, png, assumed_color_space="linear"
        )


def test_descriptor_verifier_requires_explicit_color_space_when_unknown():
    png = sample_png(12, 8)
    descriptor = descriptor_for(png, color_space="unknown")

    with pytest.raises(ImageAssetVerificationError, match="Espaço de cor desconhecido"):
        ImageAssetVerifier.verify_and_decode_png(descriptor, png)


def test_descriptor_verifier_accepts_rgba_and_checks_straight_alpha():
    width, height = 2, 1
    pixels = bytes((255, 0, 0, 0, 0, 255, 0, 255))
    raw = b"\x00" + pixels
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + ProceduralImageBackend._chunk(b"IHDR", header)
        + ProceduralImageBackend._chunk(b"IDAT", zlib.compress(raw))
        + ProceduralImageBackend._chunk(b"IEND", b"")
    )
    descriptor = descriptor_for(
        png, width=width, height=height, color_space="srgb", alpha_mode="straight"
    )

    decoded = ImageAssetVerifier.verify_and_decode_png(descriptor, png)

    assert decoded.texture.channels == 4
    assert decoded.texture.pixels == pixels
    assert decoded.asset.verification["actual_alpha_mode"] == "straight"


def test_decoder_reuses_integrity_gate_and_rejects_corrupted_content():
    png = bytearray(sample_png())
    png[-8] ^= 0x01

    with pytest.raises(ImageAssetVerificationError):
        ImageAssetVerifier.decode_png_rgb_bytes(
            bytes(png),
            asset_id="decoded-bad",
            source_kind="user_upload",
            source_ref="upload://session/decoded-bad",
        )


def test_stream_verification_reads_bounded_chunks_and_does_not_close_caller_stream():
    png = sample_png(14, 5)
    stream = BytesIO(png)

    result = ImageAssetVerifier.verify_png_stream(
        stream,
        asset_id="stream-001",
        source_kind="user_upload",
        source_ref="host-stream://incoming/stream-001",
    )

    assert result.descriptor.width == 14
    assert result.descriptor.height == 5
    assert stream.closed is False


def test_stream_reader_rejects_non_binary_and_non_readable_sources():
    with pytest.raises(ImageAssetVerificationError, match="read"):
        ImageAssetVerifier.read_bounded_stream(object())

    class TextStream:
        def read(self, size):
            return "not bytes"

    with pytest.raises(ImageAssetVerificationError, match="bytes"):
        ImageAssetVerifier.read_bounded_stream(TextStream())


def test_stream_reader_enforces_size_limit_and_rejects_oversized_reads():
    class OversizedStream:
        def read(self, size):
            return b"x" * size

    with pytest.raises(ImageAssetVerificationError, match="limite"):
        ImageAssetVerifier.read_bounded_stream(OversizedStream())


def test_stream_reader_rejects_invalid_chunk_sizes_and_read_failures():
    with pytest.raises(ImageAssetVerificationError, match="chunk_size"):
        ImageAssetVerifier.read_bounded_stream(BytesIO(b""), chunk_size=True)

    class BrokenStream:
        def read(self, size):
            raise OSError("source failure")

    with pytest.raises(ImageAssetVerificationError, match="Falha ao ler"):
        ImageAssetVerifier.read_bounded_stream(BrokenStream())


def test_verifier_accepts_matching_declared_metadata_but_derives_values_from_bytes():
    png = sample_png(9, 7)

    result = verify(
        png,
        declared_mime_type="image/png",
        declared_byte_size=len(png),
        declared_sha256=hashlib.sha256(png).hexdigest(),
        declared_width=9,
        declared_height=7,
    )

    assert result.descriptor.width == 9
    assert result.descriptor.height == 7


@pytest.mark.parametrize(
    "kwargs",
    [
        {"declared_mime_type": "image/jpeg"},
        {"declared_byte_size": 1},
        {"declared_sha256": "0" * 64},
        {"declared_width": 99},
        {"declared_height": 99},
    ],
)
def test_verifier_rejects_conflicting_declared_metadata(kwargs):
    with pytest.raises(ImageAssetVerificationError):
        verify(sample_png(), **kwargs)


def test_verifier_rejects_corrupted_png_crc_and_truncated_bytes():
    png = sample_png()
    corrupted = bytearray(png)
    corrupted[29] ^= 0x01

    with pytest.raises(ImageAssetVerificationError, match="validação"):
        verify(bytes(corrupted))
    with pytest.raises(ImageAssetVerificationError, match="validação"):
        verify(png[:-5])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"declared_mime_type": ["image/png"]},
        {"declared_byte_size": True},
        {"declared_width": True},
        {"declared_height": False},
    ],
)
def test_verifier_rejects_malformed_declared_metadata_types(kwargs):
    with pytest.raises(ImageAssetVerificationError):
        verify(sample_png(1, 1), **kwargs)


@pytest.mark.parametrize(
    "width,height",
    [
        (TextureBuffer.MAX_DIMENSION + 1, 1),
        (1024, 1025),
    ],
)
def test_image_asset_verifier_rejects_texture_budget_before_decode(width, height):
    png = png_with_rgb_dimensions(width, height)

    with pytest.raises(ImageAssetVerificationError, match="Dimensões PNG fora"):
        verify(
            png,
            declared_width=width,
            declared_height=height,
        )


def test_png_texture_decoder_enforces_texture_buffer_pixel_budget():
    png = png_with_rgb_dimensions(1024, 1025)

    with pytest.raises(ImageGenerationError, match="Dimensões PNG fora"):
        ImageGenerationEngine.decode_png_texture(png, color_space="srgb")


def test_verifier_rejects_non_png_even_if_source_claims_png():
    with pytest.raises(ImageAssetVerificationError, match="Assinatura"):
        verify(b"\xff\xd8\xff" + b"jpeg-placeholder")


def test_verifier_rejects_non_bytes_empty_and_over_budget_payloads():
    with pytest.raises(ImageAssetVerificationError, match="bytes"):
        verify(bytearray(sample_png()))
    with pytest.raises(ImageAssetVerificationError, match="vazio"):
        verify(b"")
    with pytest.raises(ImageAssetVerificationError, match="limite"):
        verify(b"\x89PNG\r\n\x1a\n" + b"0" * (ImageAssetVerifier.MAX_BYTES))


def test_verifier_rejects_invalid_source_provenance_without_opening_it():
    with pytest.raises(ImageAssetVerificationError, match="proveniência"):
        verify(sample_png(), source_kind="arbitrary", source_ref="content://private/item")


def test_texture_catalog_propagates_request_cancellation():
    catalog = ImageTextureCatalog(assets=())
    token = CancellationToken()
    token.cancel()

    with pytest.raises(OperationCancelled):
        catalog.render_rgb(
            SceneSpec.default(),
            16,
            12,
            cancellation_token=token,
        )
