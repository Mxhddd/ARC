from ghosthand.services.describer import DescribeDraftEngine


def _action_types(graph):
    return [node.type.value for node in graph.actions]


def test_describe_generates_actions_from_goal():
    engine = DescribeDraftEngine()
    result = engine.describe("open settings and click save", context={"prompts": ["settings", "save"]})
    graph = result.graph
    assert len(graph.actions) >= 1
    assert result.commentary.messages[0]
    first = graph.actions[0]
    assert first.type.value == "open_app"
    assert result.graph.actions[-1].type.value == "click"
    assert result.confidence > 0.0


def test_describe_understands_tab_copy_paste_sequence():
    engine = DescribeDraftEngine()
    goal = "switch tab and copy the first thing on the page and paste it on a document"
    result = engine.describe(goal, context={"apps": ["Browser", "Document"]})
    graph = result.graph
    types = _action_types(graph)
    assert "switch_tab" in types
    assert "select_text" in types
    assert "copy" in types
    assert "paste" in types
    paste_index = types.index("paste")
    assert types[paste_index - 1] in {"switch_window", "focus_app"}
    assert result.confidence >= 0.66
    assert result.assumptions
