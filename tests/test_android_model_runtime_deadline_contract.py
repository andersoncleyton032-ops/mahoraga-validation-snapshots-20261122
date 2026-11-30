import types

import pytest

import agent.model_runtime as model_runtime_module
from agent.model_runtime import (
    AndroidContentProviderBackend,
    ModelDeadlineExceeded,
    ModelInferenceCancelled,
    ModelRuntimeError,
    ModelUnavailableError,
    ResourceRequest,
)


@pytest.mark.parametrize("deadline_field", ["", "deadline_met=unknown, "])
def test_android_provider_rejects_missing_or_invalid_deadline_receipt(deadline_field):
    backend = AndroidContentProviderBackend()
    backend._loaded = True
    calls = []
    outputs = iter([
        "Result: Bundle[{status=accepted}]",
        f"Result: Bundle[{{status=completed, {deadline_field}text_b64=SGVsbG8=}}]",
    ])

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append(method)
        return next(outputs)

    backend._call = fake_call
    request = ResourceRequest(task_class="interactive", max_duration_seconds=5)

    with pytest.raises(ModelRuntimeError, match="deadline receipt"):
        backend.generate("prompt", request=request)

    # Keep malformed terminal data available for diagnostics; never acknowledge it.
    assert calls == ["infer", "result"]


def test_android_provider_cancel_request_targets_exact_request_id():
    backend = AndroidContentProviderBackend()
    calls = []

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append((method, arg))
        return "Result: Bundle[{status=cancellation_requested}]"

    backend._call = fake_call

    assert backend.cancel_request("request-exact") == "cancellation_requested"
    assert calls == [("cancel", "request-exact")]


def test_android_provider_maps_cancelled_terminal_state_and_acknowledges_it(monkeypatch):
    backend = AndroidContentProviderBackend()
    backend._loaded = True
    calls = []
    outputs = iter([
        "Result: Bundle[{status=accepted}]",
        "Result: Bundle[{status=cancelled, request_id=req-cancelled}]",
        "Result: Bundle[{status=acknowledged}]",
    ])

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append((method, arg))
        return next(outputs)

    backend._call = fake_call
    monkeypatch.setattr(
        "agent.model_runtime.uuid.uuid4",
        lambda: types.SimpleNamespace(hex="req-cancelled"),
    )
    request = ResourceRequest(task_class="interactive", max_duration_seconds=5)

    with pytest.raises(ModelInferenceCancelled, match="cancelled"):
        backend.generate("prompt", request=request)

    assert [method for method, _ in calls] == ["infer", "result", "ack"]
    assert calls[-1][1] == "req-cancelled"


def test_android_provider_timeout_cancels_exact_request_and_acks_terminal(monkeypatch):
    backend = AndroidContentProviderBackend(poll_interval_seconds=0.01)
    backend._loaded = True
    calls = []
    outputs = {
        "infer": "Result: Bundle[{status=accepted}]",
        "result": [
            "Result: Bundle[{status=pending, request_id=req-timeout}]",
            "Result: Bundle[{status=cancelled, request_id=req-timeout}]",
        ],
        "cancel": "Result: Bundle[{status=cancellation_requested}]",
        "ack": "Result: Bundle[{status=acknowledged}]",
    }

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append((method, arg))
        if method == "result":
            return outputs[method].pop(0)
        return outputs[method]

    backend._call = fake_call
    monkeypatch.setattr(
        "agent.model_runtime.uuid.uuid4",
        lambda: types.SimpleNamespace(hex="req-timeout"),
    )
    clock = iter([0.0, 0.0, 31.0, 31.0, 31.0])
    monkeypatch.setattr(
        model_runtime_module,
        "time",
        types.SimpleNamespace(
            monotonic=lambda: next(clock),
            sleep=lambda _seconds: None,
        ),
    )

    with pytest.raises(ModelInferenceCancelled, match="wait budget expired"):
        backend.generate(
            "prompt",
            request=ResourceRequest(task_class="interactive", max_duration_seconds=0.01),
        )

    assert [method for method, _ in calls] == ["infer", "result", "cancel", "result", "ack"]
    assert calls[2] == ("cancel", "req-timeout")
    assert calls[-1] == ("ack", "req-timeout")


def test_android_provider_timeout_does_not_ack_when_cancel_transport_fails(monkeypatch):
    backend = AndroidContentProviderBackend()
    backend._loaded = True
    calls = []

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append((method, arg))
        if method == "infer":
            return "Result: Bundle[{status=accepted}]"
        if method == "result":
            return "Result: Bundle[{status=pending}]"
        if method == "cancel":
            raise ModelUnavailableError("provider unavailable")
        raise AssertionError(f"unexpected method: {method}")

    backend._call = fake_call
    monkeypatch.setattr(
        "agent.model_runtime.uuid.uuid4",
        lambda: types.SimpleNamespace(hex="req-lost-cancel"),
    )
    clock = iter([0.0, 0.0, 31.0])
    monkeypatch.setattr("agent.model_runtime.time.monotonic", lambda: next(clock))
    monkeypatch.setattr("agent.model_runtime.time.sleep", lambda _seconds: None)

    with pytest.raises(ModelDeadlineExceeded, match="native execution state is unknown"):
        backend.generate(
            "prompt",
            request=ResourceRequest(task_class="interactive", max_duration_seconds=0.01),
        )

    assert [method for method, _ in calls] == ["infer", "result", "cancel"]
    assert all(method != "ack" for method, _ in calls)


def test_android_provider_timeout_keeps_pending_result_unacknowledged(monkeypatch):
    backend = AndroidContentProviderBackend()
    backend._loaded = True
    calls = []
    result_states = iter([
        "Result: Bundle[{status=pending}]",
        "Result: Bundle[{status=pending}]",
    ])

    def fake_call(method, arg=None, timeout_seconds=15.0):
        calls.append((method, arg))
        if method == "infer":
            return "Result: Bundle[{status=accepted}]"
        if method == "result":
            return next(result_states)
        if method == "cancel":
            return "Result: Bundle[{status=cancellation_requested}]"
        raise AssertionError(f"unexpected method: {method}")

    backend._call = fake_call
    monkeypatch.setattr(
        "agent.model_runtime.uuid.uuid4",
        lambda: types.SimpleNamespace(hex="req-still-pending"),
    )
    clock = iter([0.0, 0.0, 31.0, 31.0, 31.0, 42.0])

    def fake_monotonic():
        return next(clock, 42.0)

    monkeypatch.setattr(
        model_runtime_module,
        "time",
        types.SimpleNamespace(
            monotonic=fake_monotonic,
            sleep=lambda _seconds: None,
        ),
    )

    with pytest.raises(ModelDeadlineExceeded, match="no terminal result arrived"):
        backend.generate(
            "prompt",
            request=ResourceRequest(task_class="interactive", max_duration_seconds=0.01),
        )

    assert [method for method, _ in calls] == ["infer", "result", "cancel", "result"]
    assert all(method != "ack" for method, _ in calls)


def test_android_cancellation_terminal_poll_never_exceeds_remaining_deadline(monkeypatch):
    backend = AndroidContentProviderBackend()
    backend._loaded = True
    backend.poll_interval_seconds = 0.0
    clock = [0.0]
    recorded_timeouts = []
    result_calls = [0]

    def fake_monotonic():
        return clock[0]

    def fake_call(method, arg=None, timeout_seconds=15.0):
        if method == "infer":
            return "Result: Bundle[{status=accepted}]"
        if method == "result":
            result_calls[0] += 1
            if result_calls[0] == 1:
                clock[0] = 32.0
            else:
                recorded_timeouts.append(timeout_seconds)
                clock[0] += 11.0
            return "Result: Bundle[{status=pending}]"
        raise AssertionError(f"unexpected provider method: {method}")

    monkeypatch.setattr(
        model_runtime_module,
        "time",
        types.SimpleNamespace(
            monotonic=fake_monotonic,
            sleep=lambda _seconds: None,
        ),
    )
    monkeypatch.setattr(backend, "_call", fake_call)
    monkeypatch.setattr(
        backend, "cancel_request", lambda request_id: "cancellation_requested"
    )

    with pytest.raises(ModelDeadlineExceeded, match="no terminal result arrived"):
        backend.generate(
            "prompt",
            request=ResourceRequest(task_class="interactive", max_duration_seconds=1.0),
        )

    assert recorded_timeouts == [10.0]
