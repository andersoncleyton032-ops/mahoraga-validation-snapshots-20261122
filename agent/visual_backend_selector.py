"""Evidence-gated selection of visual backends from the capability manifest."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from .image_task import ImageTaskSpec


class VisualBackendSelectionError(ValueError):
    """Invalid visual backend selection input."""


class VisualBackendSelector:
    VERSION = "0.1.0"
    REQUIRED_VALIDATION = (
        "contract_tested",
        "runtime_binding_tested",
        "runtime_bound",
        "operationally_verified",
        "real_world_validation",
    )
    ACCEPTED_MATURITY = {
        "tested_individually",
        "tested_integration",
        "validated_real",
    }

    def __init__(self, capability_manifest):
        if capability_manifest is None or not callable(
            getattr(capability_manifest, "get", None)
        ):
            raise VisualBackendSelectionError("CapabilityManifest compatível é obrigatório.")
        self.manifest = capability_manifest

    @staticmethod
    def _timestamp(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)

    @staticmethod
    def _capability_for(spec: ImageTaskSpec) -> tuple[str | None, str | None]:
        if spec.operation == "path_trace":
            if spec.backend_preference in {"auto", "cpu.pathtracer"}:
                return "image.cpu_path_trace", "cpu.pathtracer"
            return None, None
        if spec.operation == "procedural_render":
            if spec.backend_preference in {"auto", "procedural"}:
                return "image.procedural_generate", "procedural.plasma"
            return None, None
        return None, None

    def select(
        self,
        task_spec: ImageTaskSpec | Mapping[str, Any],
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if now is not None and (
            not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None
        ):
            raise VisualBackendSelectionError("now precisa ser um datetime com timezone válido.")
        if isinstance(task_spec, ImageTaskSpec):
            spec = task_spec
        elif isinstance(task_spec, Mapping):
            spec = ImageTaskSpec.from_mapping(task_spec)
        else:
            raise VisualBackendSelectionError("task_spec deve ser ImageTaskSpec ou Mapping.")
        capability_id, backend_id = self._capability_for(spec)
        if capability_id is None:
            return {
                "status": "blocked",
                "reason": "no_compatible_backend_registered",
                "operation": spec.operation,
                "backend_selected": None,
                "execution_performed": False,
            }
        if not getattr(self.manifest, "valid", False):
            return {
                "status": "blocked",
                "reason": "capability_manifest_invalid",
                "capability_id": capability_id,
                "backend_selected": None,
                "execution_performed": False,
            }
        capability = self.manifest.get(capability_id)
        if not isinstance(capability, dict):
            return {
                "status": "blocked",
                "reason": "backend_capability_missing",
                "capability_id": capability_id,
                "backend_selected": None,
                "execution_performed": False,
            }
        validation = capability.get("validation", {})
        availability = capability.get("availability", {})
        metadata = capability.get("metadata", {})
        reasons = []
        if capability.get("enabled") is not True:
            reasons.append("capability_disabled")
        if capability.get("risk") != "local_compute":
            reasons.append("backend_risk_not_local_compute")
        if capability.get("maturity_state") not in self.ACCEPTED_MATURITY:
            reasons.append("backend_maturity_not_validated")
        if not isinstance(validation, dict) or any(
            validation.get(key) is not True for key in self.REQUIRED_VALIDATION
        ):
            reasons.append("backend_validation_incomplete")
        if not isinstance(metadata, dict) or metadata.get("runtime_binding") != "bound":
            reasons.append("backend_runtime_binding_not_confirmed")
        if not isinstance(availability, dict) or availability.get("status") != "available":
            reasons.append("backend_availability_not_confirmed")
        else:
            timestamp = self._timestamp(availability.get("evidence_timestamp"))
            max_age = availability.get("max_age_seconds")
            if (
                timestamp is None
                or isinstance(max_age, bool)
                or not isinstance(max_age, int)
                or max_age <= 0
            ):
                reasons.append("backend_availability_evidence_invalid")
            else:
                reference_now = now or datetime.now(timezone.utc)
                if reference_now.tzinfo is None:
                    raise VisualBackendSelectionError("now precisa incluir timezone.")
                age = (reference_now.astimezone(timezone.utc) - timestamp).total_seconds()
                if age < 0 or age > max_age:
                    reasons.append("backend_availability_evidence_stale")
        return {
            "status": "blocked" if reasons else "selected",
            "reason": reasons[0] if reasons else "backend_passed_manifest_governance",
            "reasons": reasons,
            "capability_id": capability_id,
            "backend_selected": backend_id if not reasons else None,
            "maturity_state": capability.get("maturity_state"),
            "availability": availability.get("status") if isinstance(availability, dict) else "unknown",
            "execution_performed": False,
        }
