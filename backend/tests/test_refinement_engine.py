from ghosthand.services.planner import ActionGraph, ActionNode, ActionRisk, ActionType
from ghosthand.services.refinement import Correction, RefinementEngine, RunFeedback


def build_graph() -> ActionGraph:
    node = ActionNode(step_id="click_save", type=ActionType.CLICK, params={"button": "left"}, timeout=4.0, risk=ActionRisk.LOW)
    return ActionGraph([node])


def test_refinement_elevates_risk_after_failures():
    engine = RefinementEngine()
    feedback = RunFeedback(recipe_id=1, status="failed", steps_ok=0, steps_fail=2)
    engine.record(feedback)
    graph = build_graph()
    updated, notes = engine.propose_updates(graph, 1)
    assert updated.actions[0].risk == ActionRisk.MEDIUM
    assert notes


def test_refinement_applies_corrections():
    engine = RefinementEngine()
    correction = Correction(step_id="click_save", message="Increase anchor tolerance")
    engine.record(RunFeedback(recipe_id=2, status="failed", steps_ok=1, steps_fail=1, corrections=[correction]))
    updated, _ = engine.propose_updates(build_graph(), 2)
    assert "Increase anchor" in updated.actions[0].params["hints"][0]
