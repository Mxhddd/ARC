"""Action graph planning primitives."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional


class ActionType(str, Enum):
    FIND = "find"
    FOCUS = "focus"
    CLICK = "click"
    TYPE = "type"
    HOTKEY = "hotkey"
    WAIT_TEXT = "wait_text"
    WAIT_UIA = "wait_uia"
    VERIFY_TEXT = "verify_text"
    VERIFY_FILE = "verify_file"
    SCREENSHOT = "screenshot"
    COPY = "copy"
    PASTE = "paste"


class ActionRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class Condition:
    name: str
    description: str
    checker: Callable[[Dict[str, object]], bool] | None = None

    def evaluate(self, context: Dict[str, object]) -> bool:
        if not self.checker:
            return True
        return bool(self.checker(context))


@dataclass
class ActionNode:
    """Represents a single action in the automation graph."""

    step_id: str
    type: ActionType
    params: Dict[str, object] = field(default_factory=dict)
    preconditions: List[Condition] = field(default_factory=list)
    postconditions: List[Condition] = field(default_factory=list)
    timeout: float | None = None
    risk: ActionRisk = ActionRisk.MEDIUM

    def requires_confirmation(self) -> bool:
        return self.risk == ActionRisk.HIGH


@dataclass
class ActionGraph:
    """Ordered collection of actions with helper search operations."""

    actions: List[ActionNode] = field(default_factory=list)

    def add(self, node: ActionNode) -> None:
        self.actions.append(node)

    def extend(self, nodes: Iterable[ActionNode]) -> None:
        for node in nodes:
            self.add(node)

    def insert(self, index: int, node: ActionNode) -> None:
        self.actions.insert(index, node)

    def find(self, step_id: str) -> Optional[ActionNode]:
        for node in self.actions:
            if node.step_id == step_id:
                return node
        return None

    def iter_type(self, action_type: ActionType) -> Iterable[ActionNode]:
        for node in self.actions:
            if node.type == action_type:
                yield node

    def to_dict(self) -> Dict[str, object]:
        return {
            "actions": [
                {
                    "step_id": node.step_id,
                    "type": node.type.value,
                    "params": node.params,
                    "preconditions": [condition.description for condition in node.preconditions],
                    "postconditions": [condition.description for condition in node.postconditions],
                    "timeout": node.timeout,
                    "risk": node.risk.value,
                }
                for node in self.actions
            ]
        }


__all__ = ["ActionGraph", "ActionNode", "ActionRisk", "ActionType", "Condition"]
