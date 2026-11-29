import pytest

from agent.image_asset import ImageAssetContractError, ImageAssetDescriptor


def valid_descriptor(**overrides):
    value = {
        "schema": "mahoraga.image_asset.v1",
        "asset_id": "upload-001",
        "source_kind": "user_upload",
        "source_ref": "upload://session/item-001",
        "mime_type": "image/png",
        "byte_size": 4096,
        "content_sha256": "a" * 64,
        "width": 640,
        "height": 480,
        "orientation_degrees": 0,
        "color_space": "srgb",
        "alpha_mode": "opaque",
        "license_status": "user_supplied",
    }
    value.update(overrides)
    return value


def test_image_asset_descriptor_round_trips_as_metadata_only():
    descriptor = ImageAssetDescriptor.from_mapping(valid_descriptor())

    result = descriptor.to_dict()

    assert result["schema"] == "mahoraga.image_asset.v1"
    assert result["asset_id"] == "upload-001"
    assert result["content_sha256"] == "a" * 64
    assert result["descriptor_validation"] == "metadata_only"
    assert result["content_integrity_verified"] is False
    assert result["source_opened"] is False


def test_image_asset_descriptor_round_trips_its_complete_canonical_dict():
    descriptor = ImageAssetDescriptor.from_mapping(valid_descriptor())

    restored = ImageAssetDescriptor.from_mapping(descriptor.to_dict())

    assert restored == descriptor


@pytest.mark.parametrize(
    "claim",
    [
        {"descriptor_validation": "verified"},
        {"content_integrity_verified": True},
        {"source_opened": True},
        {"content_integrity_verified": 1},
        {"source_opened": 0},
    ],
)
def test_image_asset_descriptor_rejects_escalated_metadata_only_claims(claim):
    value = valid_descriptor()
    value.update(claim)

    with pytest.raises(ImageAssetContractError, match="Claims"):
        ImageAssetDescriptor.from_mapping(value)


def test_image_asset_descriptor_preserves_unknown_license_without_inference():
    descriptor = ImageAssetDescriptor.from_mapping(
        valid_descriptor(license_status="unknown", attribution=None)
    )

    assert descriptor.to_dict()["license_status"] == "unknown"
    assert descriptor.to_dict()["attribution"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"mime_type": "application/octet-stream"},
        {"content_sha256": "not-a-digest"},
        {"byte_size": True},
        {"byte_size": 32 * 1024 * 1024 + 1},
        {"width": 8193},
        {"width": True},
        {"width": 8192, "height": 8192},
        {"orientation_degrees": 45},
        {"orientation_degrees": False},
        {"source_kind": ["android_content_uri"]},
        {"color_space": ["srgb"]},
        {"license_status": ["licensed"]},
    ],
)
def test_image_asset_descriptor_rejects_invalid_or_over_budget_metadata(overrides):
    with pytest.raises(ImageAssetContractError):
        ImageAssetDescriptor.from_mapping(valid_descriptor(**overrides))


def test_image_asset_descriptor_rejects_unknown_fields_and_schema_versions():
    with pytest.raises(ImageAssetContractError, match="desconhecidos"):
        ImageAssetDescriptor.from_mapping(
            valid_descriptor(untrusted_execution_payload="must not be accepted")
        )

    with pytest.raises(ImageAssetContractError, match="Schema"):
        ImageAssetDescriptor.from_mapping(
            valid_descriptor(schema="mahoraga.image_asset.v99")
        )


def test_image_asset_descriptor_rejects_missing_required_fields():
    value = valid_descriptor()
    del value["content_sha256"]

    with pytest.raises(ImageAssetContractError, match="obrigatórios"):
        ImageAssetDescriptor.from_mapping(value)


def test_image_asset_descriptor_does_not_interpret_or_open_source_reference():
    value = valid_descriptor(source_ref="content://provider.example/item/42")
    descriptor = ImageAssetDescriptor.from_mapping(value)

    assert descriptor.to_dict()["source_ref"] == value["source_ref"]
    assert descriptor.to_dict()["source_opened"] is False
    assert descriptor.to_dict()["content_integrity_verified"] is False
