from ghosthand.services.planner import DEFAULT_REGISTRY, ActionGraph, ActionType


def test_from_steps_builds_typed_nodes():
    steps = [
        {"kind": "click", "metadata": {"button": "left"}},
        {"kind": "type", "metadata": {"text": "hello"}},
        {"kind": "wait", "metadata": {"duration": 2.0}},
    ]
    graph, warnings = ActionGraph.from_steps(steps, registry=DEFAULT_REGISTRY, prefix="step")
    assert not warnings
    assert len(graph.actions) == 3
    assert graph.actions[0].type == ActionType.CLICK
    assert graph.actions[1].params["text"] == "hello"
    assert graph.actions[2].timeout == 15.0


def test_from_actions_round_trip_conditions():
    graph = ActionGraph.from_actions(
        [
            {
                "step_id": "step_01",
                "type": "click",
                "params": {"button": "left"},
                "preconditions": [{"name": "ready", "description": "UI ready"}],
                "postconditions": [{"name": "clicked", "description": "Click registered"}],
                "risk": "medium",
            }
        ]
    )
    data = graph.to_dict()
    assert data["actions"][0]["preconditions"][0]["name"] == "ready"


def test_default_registry_handles_extended_actions():
    registry = DEFAULT_REGISTRY
    node, warnings = registry.compile_step(
        "select_text",
        step_id="step_01",
        metadata={"anchor": {"description": "first item"}},
    )
    assert not warnings
    assert node.type == ActionType.SELECT_TEXT
    assert node.params["anchor"]["description"] == "first item"
