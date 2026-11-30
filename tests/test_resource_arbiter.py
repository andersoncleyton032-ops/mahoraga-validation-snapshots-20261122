import copy
import threading

import pytest

from agent.resource_arbiter import ModelResourceArbiter, ResourceArbiterError


class FakeAutonomy:
    def __init__(self, *, allowed=True):
        self.allowed = allowed
        self.consumed = []

    def evaluate_work(self, session, request):
        self.consumed.append((session, request))
        if not self.allowed:
            return {"allowed": False, "reason": "governor_denied", "permit": None}
        return {
            "allowed": True,
            "permit": {
                "task_id": request["task_id"],
                "risk": request["risk"],
                "max_runtime_seconds": request["estimated_seconds"],
                "max_memory_mb": request["estimated_ram_mb"],
                "execution_performed": False,
            },
        }


class PolicyAwareAutonomy(FakeAutonomy):
    FORBIDDEN = (
        "requires_network", "requires_camera", "requires_microphone",
        "writes_project", "writes_workspace", "installs_packages",
        "changes_android", "captures_sensitive_data",
        "persistent_external_change", "requires_audio_output",
    )

    def evaluate_work(self, session, request):
        self.consumed.append((session, request))
        blocked = [key for key in self.FORBIDDEN if request.get(key) is True]
        if blocked:
            return {
                "allowed": False,
                "reason": "work_exceeds_initial_autonomy_scope",
                "permit": None,
            }
        return super().evaluate_work(session, request)


def session(*, ram=256, seconds=20, mode="foreground_charging", concurrent=1):
    return {
        "status": "bounded",
        "mode": mode,
        "budget": {
            "max_task_ram_mb": ram,
            "max_task_seconds": seconds,
            "max_concurrent_tasks": concurrent,
        },
    }


def request(task_id="task-1", *, workload="image_generation", ram=100, seconds=5):
    return {
        "task_id": task_id,
        "workload": workload,
        "estimated_ram_mb": ram,
        "estimated_seconds": seconds,
        "internal_only": False,
        "checkpointable": False,
    }


def test_reservation_tracks_shared_ram_and_runtime_and_release_is_single_use():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    first = arbiter.reserve(session(concurrent=2), request("image", ram=100, seconds=5))
    assert first["allowed"] is True
    assert first["execution_performed"] is False
    assert first["active_usage"] == {
        "ram_mb": 100.0,
        "runtime_seconds": 5.0,
        "reservation_count": 1,
    }

    second = arbiter.reserve(session(concurrent=2), request("language", workload="language_inference", ram=157, seconds=5))
    assert second["allowed"] is False
    assert second["reason"] == "aggregate_memory_budget_exceeded"

    released = arbiter.release(first["reservation"])
    assert released == {"released": True, "reason": "reservation_released"}
    assert arbiter.release(first["reservation"])["released"] is False
    assert arbiter.status()["active_reservations"] == 0


def test_aggregate_runtime_budget_is_shared_between_workloads():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    first = arbiter.reserve(session(ram=256, seconds=8, concurrent=2), request("first", ram=20, seconds=5))
    assert first["allowed"] is True
    second = arbiter.reserve(session(ram=256, seconds=8, concurrent=2), request("second", ram=20, seconds=4))
    assert second["allowed"] is False
    assert second["reason"] == "aggregate_runtime_budget_exceeded"


def test_each_reservation_requires_a_fresh_governor_permit():
    autonomy = FakeAutonomy()
    arbiter = ModelResourceArbiter(autonomy)
    assert arbiter.reserve(session(), request())["allowed"] is True
    assert len(autonomy.consumed) == 1
    assert autonomy.consumed[0][1]["risk"] == "local_compute"


def test_governor_denial_does_not_create_reservation():
    arbiter = ModelResourceArbiter(FakeAutonomy(allowed=False))
    result = arbiter.reserve(session(), request())
    assert result["allowed"] is False
    assert result["reason"] == "governor_denied"
    assert arbiter.status()["active_reservations"] == 0


def test_unknown_workload_and_invalid_estimates_are_rejected():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    denied = arbiter.reserve(session(), request(workload="remote_inference"))
    assert denied["allowed"] is False
    assert denied["reason"] == "workload_not_allowlisted"
    malformed = arbiter.reserve(session(), request(workload=[]))
    assert malformed["allowed"] is False
    assert malformed["reason"] == "workload_not_allowlisted"
    with pytest.raises(ResourceArbiterError):
        arbiter.reserve(session(), request(ram=True))
    with pytest.raises(ResourceArbiterError):
        arbiter.reserve(session(), request(seconds=float("inf")))


def test_release_rejects_forged_or_modified_reservation():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    result = arbiter.reserve(session(), request())
    forged = copy.deepcopy(result["reservation"])
    forged["ram_mb"] = 1
    assert arbiter.release(forged)["released"] is False
    assert arbiter.status()["active_reservations"] == 1


def test_concurrent_admission_never_exceeds_aggregate_memory_budget():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    barrier = threading.Barrier(3)
    results = []

    def worker(task_id):
        barrier.wait()
        results.append(
            arbiter.reserve(
                session(ram=150, seconds=20),
                request(task_id, ram=100, seconds=2),
            )
        )

    threads = [
        threading.Thread(target=worker, args=("one",)),
        threading.Thread(target=worker, args=("two",)),
    ]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(timeout=2)

    assert len(results) == 2
    assert sum(item["allowed"] for item in results) == 1
    assert arbiter.status()["reserved_ram_mb"] == 100.0


def test_reservation_capacity_is_bounded(monkeypatch):
    monkeypatch.setattr(ModelResourceArbiter, "MAX_RESERVATIONS", 1)
    arbiter = ModelResourceArbiter(FakeAutonomy())
    first = arbiter.reserve(session(), request("first", ram=10, seconds=1))
    assert first["allowed"] is True
    second = arbiter.reserve(session(), request("second", ram=10, seconds=1))
    assert second["allowed"] is False
    assert second["reason"] == "reservation_capacity_full"



def test_session_concurrency_budget_is_enforced_even_when_ram_and_time_allow_more():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    first = arbiter.reserve(session(ram=512, seconds=60), request("first", ram=100, seconds=5))
    assert first["allowed"] is True

    second = arbiter.reserve(session(ram=512, seconds=60), request("second", ram=100, seconds=5))
    assert second["allowed"] is False
    assert second["reason"] == "concurrent_task_budget_exceeded"
    assert second["active_tasks"] == 1
    assert second["max_concurrent_tasks"] == 1
    assert arbiter.status()["active_reservations"] == 1


def test_invalid_session_concurrency_budget_fails_closed():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    for invalid in (None, True, -1, 33, 1.5):
        current = session()
        current["budget"]["max_concurrent_tasks"] = invalid
        result = arbiter.reserve(current, request())
        assert result["allowed"] is False
        assert result["reason"] == "resource_session_budget_invalid"
        assert arbiter.status()["active_reservations"] == 0


def test_zero_concurrency_budget_denies_all_reservations():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    current = session()
    current["budget"]["max_concurrent_tasks"] = 0
    result = arbiter.reserve(current, request())
    assert result["allowed"] is False
    assert result["reason"] == "concurrent_task_budget_exceeded"
    assert arbiter.status()["active_reservations"] == 0



@pytest.mark.parametrize(
    "restriction",
    [
        "requires_network",
        "requires_camera",
        "requires_microphone",
        "writes_project",
        "installs_packages",
        "changes_android",
        "captures_sensitive_data",
        "persistent_external_change",
        "requires_audio_output",
    ],
)
def test_arbiter_forwards_restricted_work_to_autonomy_governor(restriction):
    autonomy = PolicyAwareAutonomy()
    arbiter = ModelResourceArbiter(autonomy)
    requested = request()
    requested[restriction] = True
    result = arbiter.reserve(session(), requested)
    assert result["allowed"] is False
    assert result["reason"] == "work_exceeds_initial_autonomy_scope"
    assert arbiter.status()["active_reservations"] == 0


def test_arbiter_rejects_unknown_request_fields_instead_of_silently_ignoring_them():
    arbiter = ModelResourceArbiter(FakeAutonomy())
    requested = request()
    requested["requires_privileged_shell"] = True
    with pytest.raises(ResourceArbiterError, match="Campos desconhecidos"):
        arbiter.reserve(session(), requested)
    assert arbiter.status()["active_reservations"] == 0



def test_reservation_lease_covers_the_admitted_runtime_estimate(monkeypatch):
    monkeypatch.setattr("agent.resource_arbiter.time.monotonic", lambda: 100.0)
    arbiter = ModelResourceArbiter(FakeAutonomy())
    short = arbiter.reserve(session(), request("short", seconds=5))
    long = arbiter.reserve(
        session(ram=512, seconds=120),
        request("long", ram=100, seconds=40),
    )
    assert short["allowed"] is True
    assert long["allowed"] is False
    assert long["reason"] == "concurrent_task_budget_exceeded"
    assert short["reservation"]["expires_in_seconds"] == 30.0

    assert arbiter.release(short["reservation"])["released"] is True
    long = arbiter.reserve(
        session(ram=512, seconds=120),
        request("long", ram=100, seconds=40),
    )
    assert long["allowed"] is True
    assert long["reservation"]["expires_in_seconds"] == 45.0


@pytest.mark.parametrize("field", sorted(ModelResourceArbiter.BOOLEAN_REQUEST_FIELDS))
@pytest.mark.parametrize("invalid", [1, "true", None, []])
def test_arbiter_rejects_non_boolean_restriction_flags(field, invalid):
    arbiter = ModelResourceArbiter(FakeAutonomy())
    requested = request()
    requested[field] = invalid
    with pytest.raises(ResourceArbiterError, match="precisa ser booleano"):
        arbiter.reserve(session(), requested)
    assert arbiter.status()["active_reservations"] == 0

def test_arbiter_instances_share_process_reservations_for_the_same_scope():
    first_arbiter = ModelResourceArbiter(
        FakeAutonomy(), coordination_key="mahoraga-test-device"
    )
    second_arbiter = ModelResourceArbiter(
        FakeAutonomy(), coordination_key="mahoraga-test-device"
    )
    first_budget = session(ram=150, seconds=20)
    second_budget = session(ram=150, seconds=20)
    first_budget["budget"]["max_concurrent_tasks"] = 2
    second_budget["budget"]["max_concurrent_tasks"] = 2

    first = first_arbiter.reserve(
        first_budget, request("first-core", ram=100, seconds=5)
    )
    second = second_arbiter.reserve(
        second_budget, request("second-core", ram=60, seconds=5)
    )

    assert first["allowed"] is True
    assert second["allowed"] is False
    assert second["reason"] == "aggregate_memory_budget_exceeded"
    assert second_arbiter.status()["active_reservations"] == 1
    assert second_arbiter.status()["coordination_scope"] == "process_shared"
    assert second_arbiter.status()["cross_process_coordination"] is False

    released = second_arbiter.release(first["reservation"])
    assert released == {"released": True, "reason": "reservation_released"}
    assert first_arbiter.status()["active_reservations"] == 0


def test_arbiter_instances_with_different_scopes_keep_reservations_isolated():
    first_arbiter = ModelResourceArbiter(
        FakeAutonomy(), coordination_key="mahoraga-test-device-a"
    )
    second_arbiter = ModelResourceArbiter(
        FakeAutonomy(), coordination_key="mahoraga-test-device-b"
    )
    first_budget = session(ram=150, seconds=20)
    second_budget = session(ram=150, seconds=20)
    first_budget["budget"]["max_concurrent_tasks"] = 2
    second_budget["budget"]["max_concurrent_tasks"] = 2

    first = first_arbiter.reserve(
        first_budget, request("scope-a", ram=100, seconds=5)
    )
    second = second_arbiter.reserve(
        second_budget, request("scope-b", ram=60, seconds=5)
    )

    assert first["allowed"] is True
    assert second["allowed"] is True
    assert first_arbiter.status()["active_reservations"] == 1
    assert second_arbiter.status()["active_reservations"] == 1


def test_arbiter_rejects_invalid_coordination_scope():
    with pytest.raises(ResourceArbiterError):
        ModelResourceArbiter(FakeAutonomy(), coordination_key="")
    with pytest.raises(ResourceArbiterError):
        ModelResourceArbiter(FakeAutonomy(), coordination_key=123)

