from concurrent.futures import ThreadPoolExecutor
import threading

from agent.cognitive_fabric import CognitiveFabric, CognitiveFabricError, SignalDraft


def test_concurrent_duplicate_subscriptions_are_serialized():
    fabric = CognitiveFabric()
    fabric.configure_connectome(
        component_ids=["core"],
        verified_relationships={},
    )
    barrier = threading.Barrier(8)

    def subscribe(_):
        barrier.wait(timeout=3)
        try:
            fabric.subscribe("cycle.started", "core", lambda signal, workspace: None)
            return "subscribed"
        except CognitiveFabricError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(subscribe, range(8)))

    assert results.count("subscribed") == 1
    assert results.count("rejected") == 7


def test_publish_uses_one_registry_snapshot_during_live_reconfiguration():
    fabric = CognitiveFabric()
    fabric.configure_connectome(
        component_ids=["source", "middle", "target"],
        verified_relationships={},
    )
    handler_entered = threading.Event()
    release_handler = threading.Event()
    delivered = []
    errors = []

    def first_handler(signal, workspace):
        handler_entered.set()
        if not release_handler.wait(timeout=3):
            raise TimeoutError("test did not release first handler")
        return SignalDraft(
            topic="cycle.continued",
            source="middle",
            target="target",
            payload={"continued": True},
        )

    def second_handler(signal, workspace):
        delivered.append(signal.payload["continued"])
        return None

    fabric.subscribe("cycle.started", "middle", first_handler)
    fabric.subscribe("cycle.continued", "target", second_handler)
    workspace = fabric.new_workspace()

    def publish():
        try:
            fabric.publish(
                workspace,
                SignalDraft(
                    topic="cycle.started",
                    source="source",
                    target="middle",
                    payload={},
                ),
            )
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=publish)
    worker.start()
    assert handler_entered.wait(timeout=3)

    # Remove the target while the current cycle is paused inside its first handler.
    # The in-flight cycle must retain its original, internally consistent snapshot.
    fabric.configure_connectome(
        component_ids=["source", "middle"],
        verified_relationships={},
    )
    release_handler.set()
    worker.join(timeout=3)

    assert not worker.is_alive()
    assert errors == []
    assert delivered == [True]
    assert len(workspace.signals) == 2


def test_concurrent_subscriptions_cannot_exceed_topic_capacity():
    fabric = CognitiveFabric()
    components = [f"component_{index}" for index in range(20)]
    fabric.configure_connectome(
        component_ids=components,
        verified_relationships={},
    )
    barrier = threading.Barrier(len(components))

    def subscribe(component_id):
        barrier.wait(timeout=3)
        try:
            fabric.subscribe("capacity.probe", component_id, lambda signal, workspace: None)
            return "subscribed"
        except CognitiveFabricError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=len(components)) as executor:
        results = list(executor.map(subscribe, components))

    assert results.count("subscribed") == fabric.MAX_SUBSCRIBERS_PER_TOPIC
    assert results.count("rejected") == (
        len(components) - fabric.MAX_SUBSCRIBERS_PER_TOPIC
    )
