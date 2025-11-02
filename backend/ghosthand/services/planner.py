"""Action graph planning primitives and DSL helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


class ActionType(str, Enum):
    FIND = "find"
    FOCUS = "focus"
    FOCUS_APP = "focus_app"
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
    SELECT_TEXT = "select_text"
    SWITCH_TAB = "switch_tab"
    SWITCH_WINDOW = "switch_window"
    NAVIGATE_URL = "navigate_url"
    SCROLL = "scroll"
    OPEN_APP = "open_app"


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


@dataclass(slots=True)
class ActionParameterSpec:
    """Describes a supported parameter on an action schema."""

    name: str
    description: str
    required: bool = False
    default: object | None = None


@dataclass(slots=True)
class ActionSchema:
    """Declarative specification used to compile recorder steps."""

    action_type: ActionType
    label: str
    description: str
    params: Dict[str, ActionParameterSpec] = field(default_factory=dict)
    default_preconditions: Sequence[Condition] = field(default_factory=list)
    default_postconditions: Sequence[Condition] = field(default_factory=list)
    default_timeout: float | None = None
    default_risk: ActionRisk = ActionRisk.MEDIUM

    def instantiate(
        self,
        step_id: str,
        *,
        params: Dict[str, object] | None = None,
        preconditions: Sequence[Condition] | None = None,
        postconditions: Sequence[Condition] | None = None,
        timeout: float | None = None,
        risk: ActionRisk | None = None,
    ) -> ActionNode:
        merged_params: Dict[str, object] = {}
        params = params or {}
        for name, spec in self.params.items():
            if name in params:
                merged_params[name] = params[name]
            elif spec.required:
                raise ValueError(f"missing required parameter '{name}' for {self.action_type.value}")
            elif spec.default is not None:
                merged_params[name] = spec.default
        extra_params = {name: value for name, value in params.items() if name not in merged_params}
        merged_params.update(extra_params)
        node = ActionNode(
            step_id=step_id,
            type=self.action_type,
            params=merged_params,
            preconditions=list(preconditions or self.default_preconditions),
            postconditions=list(postconditions or self.default_postconditions),
            timeout=self.default_timeout if timeout is None else timeout,
            risk=risk or self.default_risk,
        )
        return node


class ActionRegistry:
    """Keeps the catalog of schemas used by the planner DSL."""

    def __init__(self) -> None:
        self._schemas: Dict[str, ActionSchema] = {}

    def register(self, name: str, schema: ActionSchema) -> None:
        self._schemas[name] = schema

    def get(self, name: str) -> ActionSchema:
        try:
            return self._schemas[name]
        except KeyError as exc:  # pragma: no cover - defensive branch
            raise KeyError(f"unknown action schema '{name}'") from exc

    def compile_step(
        self,
        step_kind: str,
        *,
        step_id: str,
        metadata: Dict[str, object],
    ) -> Tuple[ActionNode, List[str]]:
        warnings: List[str] = []
        kind = step_kind.lower()
        if kind not in self._schemas:
            fallback = ActionSchema(
                action_type=ActionType.WAIT_UIA,
                label="Fallback",
                description="Fallback wait when recorder emitted an unknown step.",
                default_timeout=metadata.get("duration"),
            )
            warnings.append(f"no schema registered for step '{step_kind}', falling back to wait")
            return fallback.instantiate(step_id, params=metadata), warnings

        schema = self._schemas[kind]
        params = dict(metadata)
        return schema.instantiate(step_id, params=params), warnings


class ActionGraph:
    """Ordered collection of actions with helper search operations."""

    actions: List[ActionNode]

    def __init__(self, actions: Optional[Iterable[ActionNode]] = None) -> None:
        self.actions = list(actions or [])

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
                    "preconditions": [
                        {"name": condition.name, "description": condition.description}
                        for condition in node.preconditions
                    ],
                    "postconditions": [
                        {"name": condition.name, "description": condition.description}
                        for condition in node.postconditions
                    ],
                    "timeout": node.timeout,
                    "risk": node.risk.value,
                }
                for node in self.actions
            ]
        }

    @staticmethod
    def _conditions_from_payload(payload: Iterable[dict]) -> List[Condition]:
        conditions: List[Condition] = []
        for entry in payload:
            if isinstance(entry, dict):
                name = str(entry.get("name", "condition"))
                description = str(entry.get("description", name))
            else:
                name = "condition"
                description = str(entry)
            conditions.append(Condition(name=name, description=description))
        return conditions

    @classmethod
    def from_actions(cls, payload: Iterable[dict]) -> "ActionGraph":
        graph = cls()
        for action in payload:
            step_id = str(action.get("step_id"))
            action_type = ActionType(action.get("type", ActionType.WAIT_UIA))
            params = action.get("params") or {}
            preconditions = cls._conditions_from_payload(action.get("preconditions", []))
            postconditions = cls._conditions_from_payload(action.get("postconditions", []))
            timeout = action.get("timeout")
            risk_value = action.get("risk", ActionRisk.MEDIUM.value)
            risk = ActionRisk(risk_value) if isinstance(risk_value, str) else ActionRisk.MEDIUM
            graph.add(
                ActionNode(
                    step_id=step_id,
                    type=action_type,
                    params=params,
                    preconditions=preconditions,
                    postconditions=postconditions,
                    timeout=timeout,
                    risk=risk,
                )
            )
        return graph

    @classmethod
    def from_steps(
        cls,
        steps: Iterable[dict],
        *,
        registry: ActionRegistry,
        prefix: str = "step",
    ) -> Tuple["ActionGraph", List[str]]:
        graph = cls()
        warnings: List[str] = []
        for index, step in enumerate(steps, start=1):
            step_kind = str(step.get("kind", "unknown"))
            metadata = step.get("metadata") or {}
            if not isinstance(metadata, dict):
                metadata = {"payload": metadata}
                warnings.append(f"step {index} metadata was not a dict; wrapped in payload")
            anchors = step.get("anchors") or []
            if anchors:
                metadata = {**metadata, "anchors": anchors}
            step_id = metadata.get("step_id") or f"{prefix}_{index:02d}"
            node, node_warnings = registry.compile_step(step_kind, step_id=step_id, metadata=metadata)
            warnings.extend([f"{step_id}: {message}" for message in node_warnings])
            graph.add(node)
        return graph, warnings


def default_registry() -> ActionRegistry:
    registry = ActionRegistry()
    registry.register(
        "find",
        ActionSchema(
            action_type=ActionType.FIND,
            label="Find",
            description="Resolve an element and cache it in the execution context.",
            params={
                "anchor": ActionParameterSpec(
                    name="anchor",
                    description="Anchor metadata used for lookup.",
                    required=True,
                ),
            },
            default_preconditions=[
                Condition(name="anchor_present", description="Anchor metadata present"),
            ],
            default_postconditions=[
                Condition(name="element_resolved", description="UI element located and cached"),
            ],
            default_timeout=5.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "focus",
        ActionSchema(
            action_type=ActionType.FOCUS,
            label="Focus Element",
            description="Bring a UI element into focus using the provided anchor.",
            params={
                "anchor": ActionParameterSpec(
                    name="anchor",
                    description="Anchor metadata used for focusing the element.",
                    required=True,
                ),
            },
            default_preconditions=[
                Condition(name="element_resolved", description="Element resolved via anchor"),
            ],
            default_postconditions=[
                Condition(name="element_focused", description="Element focus state confirmed"),
            ],
            default_timeout=5.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "click",
        ActionSchema(
            action_type=ActionType.CLICK,
            label="Click",
            description="Click an element resolved via fused anchors.",
            params={
                "anchor": ActionParameterSpec(
                    name="anchor",
                    description="Resolved anchor metadata used by the executor.",
                    required=False,
                ),
                "button": ActionParameterSpec(
                    name="button",
                    description="Mouse button to click.",
                    default="left",
                ),
            },
            default_preconditions=[
                Condition(name="anchor_resolves", description="Anchor resolves to a visible element"),
            ],
            default_postconditions=[
                Condition(name="click_registered", description="UI event loop registered the click"),
            ],
            default_timeout=5.0,
            default_risk=ActionRisk.MEDIUM,
        ),
    )
    registry.register(
        "select_text",
        ActionSchema(
            action_type=ActionType.SELECT_TEXT,
            label="Select Text",
            description="Highlight or select text content within a target region.",
            params={
                "anchor": ActionParameterSpec(
                    name="anchor",
                    description="Anchor describing where to select text from.",
                ),
                "strategy": ActionParameterSpec(
                    name="strategy",
                    description="Selection strategy such as 'double_click' or 'all'.",
                    default="semantic",
                ),
            },
            default_preconditions=[
                Condition(name="text_visible", description="Target text is visible on screen"),
            ],
            default_postconditions=[
                Condition(name="text_selected", description="Desired text range selected"),
            ],
            default_timeout=4.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "copy",
        ActionSchema(
            action_type=ActionType.COPY,
            label="Copy",
            description="Copy the active selection or target payload to the clipboard.",
            params={
                "source": ActionParameterSpec(
                    name="source",
                    description="Description of the clipboard source.",
                    default="selection",
                ),
                "keys": ActionParameterSpec(
                    name="keys",
                    description="Override hotkey chord for copy.",
                    default=("ctrl", "c"),
                ),
            },
            default_preconditions=[
                Condition(name="selection_active", description="Selection contains desired content"),
            ],
            default_postconditions=[
                Condition(name="clipboard_updated", description="Clipboard updated with copied data"),
            ],
            default_timeout=2.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "paste",
        ActionSchema(
            action_type=ActionType.PASTE,
            label="Paste",
            description="Paste clipboard contents into the focused destination.",
            params={
                "destination": ActionParameterSpec(
                    name="destination",
                    description="Human readable destination label.",
                    default="focused field",
                ),
                "keys": ActionParameterSpec(
                    name="keys",
                    description="Override hotkey chord for paste.",
                    default=("ctrl", "v"),
                ),
            },
            default_preconditions=[
                Condition(name="clipboard_ready", description="Clipboard populated with latest copy"),
            ],
            default_postconditions=[
                Condition(name="paste_committed", description="Clipboard contents inserted"),
            ],
            default_timeout=2.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "type",
        ActionSchema(
            action_type=ActionType.TYPE,
            label="Type",
            description="Type text into the focused field.",
            params={
                "text": ActionParameterSpec(
                    name="text",
                    description="Text payload to type.",
                    required=True,
                ),
                "clear": ActionParameterSpec(
                    name="clear",
                    description="Whether to clear existing value before typing.",
                    default=True,
                ),
            },
            default_preconditions=[
                Condition(name="field_focused", description="Target field is focused"),
            ],
            default_postconditions=[
                Condition(name="text_committed", description="Text value committed to the UI"),
            ],
            default_timeout=10.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "wait",
        ActionSchema(
            action_type=ActionType.WAIT_UIA,
            label="Wait",
            description="Wait for a UI condition or fixed duration.",
            params={
                "duration": ActionParameterSpec(
                    name="duration",
                    description="Duration to wait in seconds.",
                    default=1.0,
                ),
                "until": ActionParameterSpec(
                    name="until",
                    description="Optional UIA condition to wait for.",
                ),
            },
            default_preconditions=[
                Condition(name="pre_wait_state", description="UI is stable before waiting"),
            ],
            default_postconditions=[
                Condition(name="post_wait_state", description="Desired UI state observed"),
            ],
            default_timeout=15.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "screenshot",
        ActionSchema(
            action_type=ActionType.SCREENSHOT,
            label="Screenshot",
            description="Capture a screenshot for auditing.",
            params={
                "region": ActionParameterSpec(
                    name="region",
                    description="Optional capture bounds.",
                ),
            },
            default_preconditions=[],
            default_postconditions=[
                Condition(name="screenshot_saved", description="Screenshot stored on disk"),
            ],
            default_timeout=3.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "switch_tab",
        ActionSchema(
            action_type=ActionType.SWITCH_TAB,
            label="Switch Tab",
            description="Switch the active tab in the current application.",
            params={
                "direction": ActionParameterSpec(
                    name="direction",
                    description="Direction to switch tabs (next/previous).",
                    default="next",
                ),
                "target": ActionParameterSpec(
                    name="target",
                    description="Optional name of the tab to activate.",
                ),
                "keys": ActionParameterSpec(
                    name="keys",
                    description="Override the key chord used for switching tabs.",
                ),
            },
            default_preconditions=[
                Condition(name="app_has_tabs", description="Application exposes a tab control"),
            ],
            default_postconditions=[
                Condition(name="tab_focused", description="Requested tab became active"),
            ],
            default_timeout=3.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "switch_window",
        ActionSchema(
            action_type=ActionType.SWITCH_WINDOW,
            label="Switch Window",
            description="Switch focus to another application window.",
            params={
                "target": ActionParameterSpec(
                    name="target",
                    description="Name of the window or application to focus.",
                ),
                "keys": ActionParameterSpec(
                    name="keys",
                    description="Override hotkey chord for switching windows.",
                ),
            },
            default_preconditions=[
                Condition(name="window_available", description="Target window is available"),
            ],
            default_postconditions=[
                Condition(name="window_focused", description="Target window in foreground"),
            ],
            default_timeout=3.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "focus_app",
        ActionSchema(
            action_type=ActionType.FOCUS_APP,
            label="Focus Application",
            description="Bring a named application window to the foreground.",
            params={
                "application": ActionParameterSpec(
                    name="application",
                    description="Application name or identifier.",
                    required=True,
                ),
                "strategy": ActionParameterSpec(
                    name="strategy",
                    description="Focusing strategy (uia, title_match, hotkey).",
                    default="title_match",
                ),
            },
            default_preconditions=[
                Condition(name="application_running", description="Application process is running"),
            ],
            default_postconditions=[
                Condition(name="application_focused", description="Application window focused"),
            ],
            default_timeout=6.0,
            default_risk=ActionRisk.MEDIUM,
        ),
    )
    registry.register(
        "open_app",
        ActionSchema(
            action_type=ActionType.OPEN_APP,
            label="Open Application",
            description="Launch an application given its name or executable path.",
            params={
                "application": ActionParameterSpec(
                    name="application",
                    description="Human readable application name.",
                    required=True,
                ),
                "path": ActionParameterSpec(
                    name="path",
                    description="Optional executable path override.",
                ),
                "arguments": ActionParameterSpec(
                    name="arguments",
                    description="Optional command-line arguments.",
                ),
            },
            default_preconditions=[
                Condition(name="application_installed", description="Application exists on device"),
            ],
            default_postconditions=[
                Condition(name="application_started", description="Application process launched"),
            ],
            default_timeout=10.0,
            default_risk=ActionRisk.MEDIUM,
        ),
    )
    registry.register(
        "navigate",
        ActionSchema(
            action_type=ActionType.NAVIGATE_URL,
            label="Navigate",
            description="Navigate within an application or browser to a destination URL or page.",
            params={
                "url": ActionParameterSpec(
                    name="url",
                    description="URL or route to navigate to.",
                    required=True,
                ),
                "method": ActionParameterSpec(
                    name="method",
                    description="Navigation method (hotkey, address_bar, in_app).",
                    default="hotkey",
                ),
            },
            default_preconditions=[
                Condition(name="app_ready", description="Application ready for navigation"),
            ],
            default_postconditions=[
                Condition(name="destination_loaded", description="Destination view loaded"),
            ],
            default_timeout=15.0,
            default_risk=ActionRisk.MEDIUM,
        ),
    )
    registry.register(
        "scroll",
        ActionSchema(
            action_type=ActionType.SCROLL,
            label="Scroll",
            description="Scroll the viewport by a given amount.",
            params={
                "direction": ActionParameterSpec(
                    name="direction",
                    description="Scroll direction (up/down).",
                    default="down",
                ),
                "amount": ActionParameterSpec(
                    name="amount",
                    description="Scroll ticks or pixels to move.",
                    default=1,
                ),
                "anchor": ActionParameterSpec(
                    name="anchor",
                    description="Optional anchor to scroll within.",
                ),
            },
            default_preconditions=[
                Condition(name="viewport_active", description="Viewport ready to receive scroll"),
            ],
            default_postconditions=[
                Condition(name="viewport_scrolled", description="Scroll action applied"),
            ],
            default_timeout=2.0,
            default_risk=ActionRisk.LOW,
        ),
    )
    registry.register(
        "hotkey",
        ActionSchema(
            action_type=ActionType.HOTKEY,
            label="Hotkey",
            description="Send a hotkey chord to the active application.",
            params={
                "keys": ActionParameterSpec(
                    name="keys",
                    description="Key combination to send.",
                    required=True,
                ),
            },
            default_preconditions=[
                Condition(name="app_in_foreground", description="Target app is in the foreground"),
            ],
            default_postconditions=[
                Condition(name="hotkey_handled", description="Application handled the hotkey"),
            ],
            default_timeout=2.0,
            default_risk=ActionRisk.MEDIUM,
        ),
    )
    return registry


DEFAULT_REGISTRY = default_registry()


__all__ = [
    "ActionGraph",
    "ActionNode",
    "ActionParameterSpec",
    "ActionRegistry",
    "ActionRisk",
    "ActionSchema",
    "ActionType",
    "Condition",
    "DEFAULT_REGISTRY",
    "default_registry",
]
