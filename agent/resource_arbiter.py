"""Shared, bounded admission control for concurrent local compute workloads.

The arbiter reserves capacity only. It does not launch models, render images,
start workers, or infer that a reservation is proof of actual memory usage.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import weakref
from typing import Any


class ResourceArbiterError(ValueError):
    """Invalid resource reservation request."""


class _ReservationPool:
    """Process-local coordination state shared by cores using one resource scope."""

    __slots__ = ("lock", "secret", "reservations", "__weakref__")

    def __init__(self):
        self.lock = threading.RLock()
        self.secret = secrets.token_bytes(32)
        self.reservations: dict[str, dict[str, Any]] = {}


class ModelResourceArbiter:
    """Bounded admission controller with optional process-shared reservations.

    A coordination key shares leases across IntegratedCore instances in this
    Python process. It does not coordinate separate OS processes or measure
    actual RSS, GPU memory, battery use or runtime.
    """

    VERSION = "0.2.0"
    _SHARED_POOLS_LOCK = threading.Lock()
    _SHARED_POOLS: weakref.WeakValueDictionary[str, _ReservationPool] = (
        weakref.WeakValueDictionary()
    )
    MAX_RESERVATIONS = 32
    RESERVATION_TTL_SECONDS = 30.0
    RESERVATION_TTL_GRACE_SECONDS = 5.0
    MAX_TASK_RAM_MB = 1_000_000.0
    MAX_TASK_SECONDS = 3600.0
    ALLOWED_WORKLOADS = {
        "language_inference",
        "image_generation",
        "image_transform",
        "embedding",
        "perception",
        "local_analysis",
    }
    REQUEST_FIELDS = {
        "task_id", "workload", "estimated_ram_mb", "estimated_seconds",
        "internal_only", "checkpointable", "writes_workspace",
        "requires_network", "requires_camera", "requires_microphone",
        "writes_project", "installs_packages", "changes_android",
        "captures_sensitive_data", "persistent_external_change",
        "requires_audio_output",
    }
    BOOLEAN_REQUEST_FIELDS = {
        "internal_only", "checkpointable", "writes_workspace",
        "requires_network", "requires_camera", "requires_microphone",
        "writes_project", "installs_packages", "changes_android",
        "captures_sensitive_data", "persistent_external_change",
        "requires_audio_output",
    }

    def __init__(self, autonomy_governor, *, coordination_key: str | None = None):
        if autonomy_governor is None or not callable(
            getattr(autonomy_governor, "evaluate_work", None)
        ):
            raise ResourceArbiterError("AutonomyGovernor compatível é obrigatório.")
        if coordination_key is not None and (
            not isinstance(coordination_key, str)
            or not coordination_key.strip()
            or len(coordination_key) > 512
        ):
            raise ResourceArbiterError("coordination_key precisa ser texto não vazio de até 512 caracteres.")
        self.autonomy = autonomy_governor
        self.coordination_key = coordination_key
        if coordination_key is None:
            pool = _ReservationPool()
        else:
            with self._SHARED_POOLS_LOCK:
                pool = self._SHARED_POOLS.get(coordination_key)
                if pool is None:
                    pool = _ReservationPool()
                    self._SHARED_POOLS[coordination_key] = pool
        self._pool = pool
        self._lock = pool.lock
        self._secret = pool.secret
        self._reservations = pool.reservations

    @staticmethod
    def _number(value: Any, *, minimum: float, maximum: float) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if number != number or number in (float("inf"), float("-inf")):
            return None
        return number if minimum <= number <= maximum else None

    def _proof(self, payload: dict[str, Any]) -> str:
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        return hmac.new(self._secret, encoded, hashlib.sha256).hexdigest()

    def _purge_expired_locked(self, now: float) -> list[str]:
        expired = [
            key for key, item in self._reservations.items()
            if item["deadline"] <= now
        ]
        for key in expired:
            self._reservations.pop(key, None)
        return expired

    def _active_usage_locked(self, now: float) -> tuple[float, float]:
        self._purge_expired_locked(now)
        return (
            sum(item["ram_mb"] for item in self._reservations.values()),
            sum(item["runtime_seconds"] for item in self._reservations.values()),
        )

    def reserve(self, session: dict, request: dict) -> dict:
        """Admit one bounded workload and return a short-lived opaque lease.

        A fresh AutonomyGovernor session is required per reservation. Aggregate
        RAM is checked against that session's current budget while holding a lock.
        Runtime is an admission estimate, not a wall-clock watchdog.
        """
        if not isinstance(session, dict) or not isinstance(request, dict):
            raise ResourceArbiterError("session e request precisam ser objetos.")
        unknown_fields = set(request) - self.REQUEST_FIELDS
        if unknown_fields:
            raise ResourceArbiterError(
                "Campos desconhecidos em request: " + ", ".join(sorted(map(str, unknown_fields)))
            )
        for field in self.BOOLEAN_REQUEST_FIELDS:
            if field in request and not isinstance(request[field], bool):
                raise ResourceArbiterError(f"{field} precisa ser booleano.")
        workload = request.get("workload")
        if not isinstance(workload, str) or workload not in self.ALLOWED_WORKLOADS:
            return {"allowed": False, "reason": "workload_not_allowlisted", "reservation": None}
        task_id = request.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 120:
            raise ResourceArbiterError("task_id precisa ser texto não vazio de até 120 caracteres.")
        ram_mb = self._number(
            request.get("estimated_ram_mb"), minimum=1, maximum=self.MAX_TASK_RAM_MB
        )
        seconds = self._number(
            request.get("estimated_seconds"), minimum=0.01, maximum=self.MAX_TASK_SECONDS
        )
        if ram_mb is None or seconds is None:
            raise ResourceArbiterError("Estimativas de RAM e duração fora dos limites.")
        work_request = {
            "task_id": task_id,
            "risk": "local_compute",
            "internal_only": request.get("internal_only", False),
            "checkpointable": request.get("checkpointable", False),
            "writes_workspace": request.get("writes_workspace", False),
            "requires_network": request.get("requires_network", False),
            "requires_camera": request.get("requires_camera", False),
            "requires_microphone": request.get("requires_microphone", False),
            "writes_project": request.get("writes_project", False),
            "installs_packages": request.get("installs_packages", False),
            "changes_android": request.get("changes_android", False),
            "captures_sensitive_data": request.get("captures_sensitive_data", False),
            "persistent_external_change": request.get("persistent_external_change", False),
            "requires_audio_output": request.get("requires_audio_output", False),
            "estimated_seconds": seconds,
            "estimated_ram_mb": ram_mb,
        }
        with self._lock:
            now = time.monotonic()
            self._purge_expired_locked(now)
            if len(self._reservations) >= self.MAX_RESERVATIONS:
                return {"allowed": False, "reason": "reservation_capacity_full", "reservation": None}
            budget = session.get("budget", {})
            if not isinstance(budget, dict):
                return {"allowed": False, "reason": "resource_session_budget_invalid", "reservation": None}
            budget_ram = self._number(
                budget.get("max_task_ram_mb"), minimum=0, maximum=self.MAX_TASK_RAM_MB
            )
            budget_seconds = self._number(
                budget.get("max_task_seconds"), minimum=0, maximum=self.MAX_TASK_SECONDS
            )
            max_concurrent = budget.get("max_concurrent_tasks")
            if (
                budget_ram is None
                or budget_seconds is None
                or isinstance(max_concurrent, bool)
                or not isinstance(max_concurrent, int)
                or not 0 <= max_concurrent <= self.MAX_RESERVATIONS
            ):
                return {"allowed": False, "reason": "resource_session_budget_invalid", "reservation": None}
            active_ram, active_seconds = self._active_usage_locked(now)
            if len(self._reservations) >= max_concurrent:
                return {
                    "allowed": False,
                    "reason": "concurrent_task_budget_exceeded",
                    "active_tasks": len(self._reservations),
                    "max_concurrent_tasks": max_concurrent,
                    "reservation": None,
                }
            if active_ram + ram_mb > budget_ram:
                return {
                    "allowed": False, "reason": "aggregate_memory_budget_exceeded",
                    "active_ram_mb": round(active_ram, 3),
                    "requested_ram_mb": ram_mb,
                    "budget_ram_mb": budget_ram,
                    "reservation": None,
                }
            if active_seconds + seconds > budget_seconds:
                return {
                    "allowed": False, "reason": "aggregate_runtime_budget_exceeded",
                    "active_runtime_seconds": round(active_seconds, 3),
                    "requested_runtime_seconds": seconds,
                    "budget_runtime_seconds": budget_seconds,
                    "reservation": None,
                }
            decision = self.autonomy.evaluate_work(session, work_request)
            if not decision.get("allowed"):
                return {
                    "allowed": False,
                    "reason": decision.get("reason", "autonomy_governor_denied"),
                    "reservation": None,
                }
            permit = decision.get("permit")
            if not isinstance(permit, dict):
                return {"allowed": False, "reason": "autonomy_permit_missing", "reservation": None}
            reservation_id = secrets.token_urlsafe(24)
            lease_ttl = max(
                self.RESERVATION_TTL_SECONDS,
                seconds + self.RESERVATION_TTL_GRACE_SECONDS,
            )
            payload = {
                "reservation_id": reservation_id,
                "task_id": task_id,
                "workload": workload,
                "ram_mb": ram_mb,
                "runtime_seconds": seconds,
                "issued_at_epoch": time.time(),
                "expires_in_seconds": lease_ttl,
                "permit": permit,
            }
            payload["proof"] = self._proof(payload)
            self._reservations[reservation_id] = {
                **payload,
                "deadline": now + lease_ttl,
            }
            return {
                "allowed": True,
                "reason": "shared_resource_capacity_reserved",
                "reservation": dict(payload),
                "active_usage": {
                    "ram_mb": round(active_ram + ram_mb, 3),
                    "runtime_seconds": round(active_seconds + seconds, 3),
                    "reservation_count": len(self._reservations),
                },
                "execution_performed": False,
            }

    def release(self, reservation: dict) -> dict:
        """Release a lease once; malformed, forged, expired and replayed leases fail."""
        if not isinstance(reservation, dict):
            return {"released": False, "reason": "reservation_invalid"}
        supplied = reservation.get("proof")
        reservation_id = reservation.get("reservation_id")
        if not isinstance(supplied, str) or not isinstance(reservation_id, str):
            return {"released": False, "reason": "reservation_invalid"}
        payload = {key: value for key, value in reservation.items() if key != "proof"}
        try:
            expected = self._proof(payload)
        except (TypeError, ValueError, RecursionError):
            return {"released": False, "reason": "reservation_invalid"}
        if not hmac.compare_digest(supplied, expected):
            return {"released": False, "reason": "reservation_proof_invalid"}
        with self._lock:
            current = self._reservations.get(reservation_id)
            if current is None or current["deadline"] <= time.monotonic():
                self._reservations.pop(reservation_id, None)
                return {"released": False, "reason": "reservation_expired_or_already_released"}
            if current["proof"] != supplied:
                return {"released": False, "reason": "reservation_mismatch"}
            self._reservations.pop(reservation_id, None)
        return {"released": True, "reason": "reservation_released"}

    def status(self) -> dict:
        """Expose aggregate reservations without leaking opaque proofs."""
        with self._lock:
            now = time.monotonic()
            self._purge_expired_locked(now)
            ram, seconds = self._active_usage_locked(now)
            workloads: dict[str, int] = {}
            for item in self._reservations.values():
                workloads[item["workload"]] = workloads.get(item["workload"], 0) + 1
            return {
                "component": "ModelResourceArbiter",
                "version": self.VERSION,
                "coordination_scope": "process_shared" if self.coordination_key else "instance_local",
                "cross_process_coordination": False,
                "active_reservations": len(self._reservations),
                "reserved_ram_mb": round(ram, 3),
                "reserved_runtime_seconds": round(seconds, 3),
                "workloads": workloads,
                "reservation_ttl_seconds": self.RESERVATION_TTL_SECONDS,
                "reservation_ttl_base_seconds": self.RESERVATION_TTL_SECONDS,
                "execution_performed": False,
                "hardware_usage_measured": False,
                "limitations": [
                    "Reservations are estimates, not measured RSS or GPU allocations.",
                    "A lease does not enforce a hard runtime timeout or terminate a workload.",
                    "Each reservation consumes one single-use AutonomyGovernor permit.",
                    "A new resource session must be sampled for each admission decision.",
                ],
            }
