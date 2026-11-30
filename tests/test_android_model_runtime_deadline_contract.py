import pytest

from agent.model_runtime import (
    AndroidContentProviderBackend,
    ModelRuntimeError,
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
