"""Execution feedback loops for adaptive planning."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List

from .planner import ActionGraph, ActionRisk


@dataclass
class Correction:
    step_id: str
    message: str
    applied: bool = False


@dataclass
class RunFeedback:
    recipe_id: int
    status: str
    steps_ok: int
    steps_fail: int
    corrections: List[Correction] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)


class RefinementEngine:
    """Aggregates run feedback to suggest plan refinements."""

    def __init__(self) -> None:
        self._history: Dict[int, List[RunFeedback]] = defaultdict(list)

    def record(self, feedback: RunFeedback) -> None:
        self._history[feedback.recipe_id].append(feedback)

    def summary(self, recipe_id: int) -> dict:
        history = self._history.get(recipe_id, [])
        runs = len(history)
        failures = sum(1 for item in history if item.steps_fail)
        corrections = sum(len(item.corrections) for item in history)
        return {
            "runs": runs,
            "failures": failures,
            "corrections": corrections,
            "last_feedback": history[-1].created_at.isoformat() if history else None,
        }

    def apply(self, graph: ActionGraph, recipe_id: int) -> List[str]:
        """Adjust action risks/timeout heuristics based on feedback history."""

        notes: List[str] = []
        history = self._history.get(recipe_id, [])
        if not history:
            return notes

        failures = sum(item.steps_fail for item in history[-3:])
        if failures:
            for node in graph.actions:
                if node.risk == ActionRisk.LOW:
                    node.risk = ActionRisk.MEDIUM
                    notes.append(f"elevated risk for {node.step_id} after repeated failures")
                node.timeout = (node.timeout or 5.0) * 1.25
        for feedback in history:
            for correction in feedback.corrections:
                action = graph.find(correction.step_id)
                if not action:
                    continue
                action.params.setdefault("hints", []).append(correction.message)
                notes.append(f"added hint to {action.step_id}: {correction.message}")
        return notes

    def propose_updates(self, graph: ActionGraph, recipe_id: int) -> tuple[ActionGraph, List[str]]:
        updated = ActionGraph(graph.actions)
        notes = self.apply(updated, recipe_id)
        return updated, notes


__all__ = ["Correction", "RunFeedback", "RefinementEngine"]
