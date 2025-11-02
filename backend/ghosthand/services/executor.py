"""Automation executor with watchdog hooks."""
from __future__ import annotations

import importlib
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, Iterable, Sequence, Tuple

from .planner import ActionNode, ActionType


class ExecutionMode(str, Enum):
    SHADOW = "shadow"
    ASSIST = "assist"
    SAFE = "safe"
    FULL = "full"


@dataclass
class ExecutionResult:
    ok: bool
    message: str
    step_id: str
    confirmation_required: bool = False


@dataclass
class FixStepRecord:
    step_id: str
    anchor: Dict[str, Any]
    error: str
    timestamp: float


class UIAutomationDriver:
    """Executes automation primitives preferring UIA patterns."""

    def __init__(self) -> None:
        self._uia = self._load_uia()
        self._mouse = self._load_mouse()
        self._keyboard = self._load_keyboard()
        self._last_frame: Dict[str, Any] = {}
        self.action_log: list[str] = []

    @staticmethod
    def _load_uia():  # pragma: no cover - import guard
        try:
            return importlib.import_module("uiautomation")
        except Exception:
            return None

    @staticmethod
    def _load_mouse():  # pragma: no cover - import guard
        try:
            return importlib.import_module("pywinauto.mouse")
        except Exception:
            return None

    @staticmethod
    def _load_keyboard():  # pragma: no cover - import guard
        try:
            return importlib.import_module("pywinauto.keyboard")
        except Exception:
            return None

    @staticmethod
    def _center(bounds: Sequence[int]) -> Tuple[int, int]:
        x1, y1, x2, y2 = map(int, bounds)
        return (x1 + x2) // 2, (y1 + y2) // 2

    def find_element(self, anchor: Dict[str, Any]):  # pragma: no cover - requires Windows
        if not self._uia:
            return None
        handle = anchor.get("handle") or anchor.get("payload", {}).get("handle")
        try:
            if handle:
                return self._uia.ControlFromHandle(int(handle))
        except Exception:
            pass
        uia = anchor.get("uia") or {}
        automation_id = uia.get("automation_id")
        name = uia.get("name")
        if automation_id:
            try:
                return self._uia.ControlFromAutomationId(str(automation_id))
            except Exception:
                pass
        if name:
            try:
                return self._uia.ControlFromName(name)
            except Exception:
                return None
        return None

    def bounds_from(self, element, anchor: Dict[str, Any]) -> Tuple[int, int, int, int]:  # pragma: no cover - Windows required
        uia_bounds = anchor.get("uia", {}).get("bounding_rectangle")
        if element and self._uia:
            try:
                rect = element.BoundingRectangle
                if rect:
                    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            except Exception:
                pass
        if uia_bounds:
            return tuple(map(int, uia_bounds))  # type: ignore[arg-type]
        if anchor.get("bounds"):
            return tuple(map(int, anchor["bounds"]))  # type: ignore[arg-type]
        return (0, 0, 0, 0)

    def invoke(self, element, anchor: Dict[str, Any], button: str = "left") -> bool:  # pragma: no cover - Windows required
        if element and self._uia:
            try:
                if element.GetInvokePattern():
                    element.GetInvokePattern().Invoke()
                    self.action_log.append("invoke_pattern")
                    return True
            except Exception:
                pass
            try:
                if element.GetSelectionItemPattern():
                    element.GetSelectionItemPattern().Select()
                    self.action_log.append("selection_pattern")
                    return True
            except Exception:
                pass
            try:
                if element.GetExpandCollapsePattern():
                    element.GetExpandCollapsePattern().Expand()
                    self.action_log.append("expand_pattern")
                    return True
            except Exception:
                pass
        bounds = anchor.get("bounds") or self.bounds_from(element, anchor)
        return self.click(bounds, button=button)

    def click(self, bounds: Sequence[int], *, button: str = "left") -> bool:
        if not bounds:
            return False
        x, y = self._center(bounds)
        if self._mouse:
            try:
                self._mouse.click(button=button, coords=(x, y))
                self.action_log.append(f"click:{button}@{x},{y}")
                return True
            except Exception:
                pass
        self.action_log.append(f"click-fallback:{button}@{x},{y}")
        return False

    def scroll(self, amount: int, *, direction: str = "down") -> None:
        wheel = int(amount)
        if direction.lower() == "up":
            wheel = abs(wheel)
        else:
            wheel = -abs(wheel)
        if self._mouse:
            try:
                self._mouse.scroll(coords=None, wheel_dist=wheel)
                self.action_log.append(f"scroll:{direction}:{amount}")
                return
            except Exception:
                pass
        self.action_log.append(f"scroll-fallback:{direction}:{amount}")

    def type_text(self, text: str) -> None:
        if self._keyboard:
            try:
                self._keyboard.send_keys(text, pause=0.02)
                self.action_log.append(f"type:{text}")
                return
            except Exception:
                pass
        self.action_log.append(f"type-fallback:{text}")

    def hotkey(self, keys: Sequence[str]) -> None:
        if self._keyboard:
            combo = "".join([f"{{{key}}}" for key in keys])
            try:
                self._keyboard.send_keys(combo, pause=0.02)
                self.action_log.append(f"hotkey:{combo}")
                return
            except Exception:
                pass
        self.action_log.append("hotkey-fallback:" + "+".join(keys))

    def capture_diagnostics(self, anchor: Dict[str, Any], error: str) -> Dict[str, Any]:
        record = {
            "anchor": anchor,
            "error": error,
            "actions": list(self.action_log[-5:]),
        }
        self._last_frame = record
        return record


class Watchdog:
    def __init__(self, panic_callback: Callable[[str], None] | None = None) -> None:
        self.panic_callback = panic_callback

    def trigger(self, reason: str) -> None:
        if self.panic_callback:
            self.panic_callback(reason)


class SmartWaiter:
    def __init__(self, poll_interval: float = 0.1) -> None:
        self.poll_interval = poll_interval

    def wait_for(
        self,
        predicate: Callable[[], bool],
        timeout: float | None,
        panic_check: Callable[[], bool],
    ) -> bool:
        if timeout is None:
            timeout = 5.0
        deadline = time.monotonic() + timeout
        while time.monotonic() <= deadline:
            if panic_check():
                raise RuntimeError("panic triggered")
            if predicate():
                return True
            time.sleep(self.poll_interval)
        return predicate()


class Executor:
    """Executes action graph nodes with smart waits and confirmation gates."""

    def __init__(
        self,
        *,
        watchdog: Watchdog | None = None,
        confirm_callback: Callable[[ActionNode], bool] | None = None,
        waiter: SmartWaiter | None = None,
        driver: UIAutomationDriver | None = None,
    ) -> None:
        self.watchdog = watchdog or Watchdog()
        self.confirm_callback = confirm_callback
        self.waiter = waiter or SmartWaiter()
        self.driver = driver or UIAutomationDriver()
        self.handlers: Dict[str, Callable[[ActionNode, Dict[str, object]], None]] = {}
        self.executed: list[str] = []
        self._panic_triggered = False
        self.diagnostics: list[FixStepRecord] = []
        self._install_default_handlers()

    def _install_default_handlers(self) -> None:
        self.register_handler(ActionType.FIND, self._handle_find)
        self.register_handler(ActionType.FOCUS, self._handle_focus)
        self.register_handler(ActionType.CLICK, self._handle_click)
        self.register_handler(ActionType.TYPE, self._handle_type)
        self.register_handler(ActionType.HOTKEY, self._handle_hotkey)
        self.register_handler(ActionType.SELECT_TEXT, self._handle_select_text)
        self.register_handler(ActionType.COPY, self._handle_copy)
        self.register_handler(ActionType.PASTE, self._handle_paste)
        self.register_handler(ActionType.SWITCH_TAB, self._handle_switch_tab)
        self.register_handler(ActionType.SWITCH_WINDOW, self._handle_switch_window)
        self.register_handler(ActionType.FOCUS_APP, self._handle_focus_app)
        self.register_handler(ActionType.OPEN_APP, self._handle_open_app)
        self.register_handler(ActionType.NAVIGATE_URL, self._handle_navigate)
        self.register_handler(ActionType.SCROLL, self._handle_scroll)

    def register_handler(self, action_type: ActionType | str, handler: Callable[[ActionNode, Dict[str, object]], None]) -> None:
        key = action_type.value if isinstance(action_type, ActionType) else str(action_type)
        self.handlers[key] = handler

    def trigger_panic(self, reason: str) -> None:
        self._panic_triggered = True
        self.watchdog.trigger(reason)

    def _should_confirm(self, node: ActionNode, mode: ExecutionMode) -> bool:
        sensitive = bool(node.params.get("sensitive"))
        explicit_confirm = bool(node.params.get("confirm", False))
        if node.requires_confirmation():
            return True
        if mode == ExecutionMode.SAFE:
            return sensitive or explicit_confirm
        if mode == ExecutionMode.ASSIST:
            return explicit_confirm
        return False

    def _panic_check(self) -> bool:
        return self._panic_triggered

    def _ensure_conditions(self, conditions, node: ActionNode, context: Dict[str, object], stage: str) -> tuple[bool, str]:
        for condition in conditions:
            if condition.evaluate(context):
                continue
            timeout = float(node.timeout or node.params.get("timeout", 5.0))
            try:
                if not self.waiter.wait_for(lambda cond=condition: cond.evaluate(context), timeout, self._panic_check):
                    return False, f"{stage}condition failed: {condition.description}"
            except RuntimeError as exc:
                return False, str(exc)
        return True, ""

    def _default_wait_handler(self, node: ActionNode, context: Dict[str, object]) -> None:
        condition = node.params.get("condition")
        if not callable(condition):
            raise RuntimeError("wait step missing callable condition")
        timeout = float(node.timeout or node.params.get("timeout", 5.0))
        if not self.waiter.wait_for(lambda: bool(condition(context)), timeout, self._panic_check):
            raise TimeoutError(f"timeout waiting for {node.step_id}")

    def _resolve_anchor(self, node: ActionNode, context: Dict[str, object]) -> Dict[str, Any]:
        anchor = node.params.get("anchor") or context.get("current_anchor")
        if not anchor:
            raise RuntimeError(f"step {node.step_id} missing anchor metadata")
        return anchor

    def _handle_find(self, node: ActionNode, context: Dict[str, object]) -> None:
        anchor = self._resolve_anchor(node, context)
        element = self.driver.find_element(anchor)
        bounds = self.driver.bounds_from(element, anchor)
        if not bounds or bounds == (0, 0, 0, 0):
            raise RuntimeError(f"unable to locate element for {node.step_id}")
        context["current_element"] = element
        context["current_anchor"] = anchor
        context["current_bounds"] = bounds

    def _handle_focus(self, node: ActionNode, context: Dict[str, object]) -> None:
        anchor = self._resolve_anchor(node, context)
        element = context.get("current_element") or self.driver.find_element(anchor)
        if element and hasattr(element, "SetFocus"):
            try:
                element.SetFocus()
                context["current_element"] = element
                context["current_anchor"] = anchor
                context["current_bounds"] = self.driver.bounds_from(element, anchor)
                self.driver.action_log.append("focus:uia")
                return
            except Exception:
                pass
        bounds = context.get("current_bounds") or anchor.get("bounds")
        if bounds:
            self.driver.click(bounds, button="left")
            context["current_anchor"] = anchor
            context["current_bounds"] = tuple(bounds)  # type: ignore[arg-type]
            return
        raise RuntimeError(f"unable to focus element for {node.step_id}")

    def _handle_click(self, node: ActionNode, context: Dict[str, object]) -> None:
        anchor = self._resolve_anchor(node, context)
        element = context.get("current_element") or self.driver.find_element(anchor)
        button = node.params.get("button", "left")
        if not self.driver.invoke(element, anchor, button=button):
            bounds = context.get("current_bounds") or anchor.get("bounds")
            if not bounds:
                raise RuntimeError(f"missing bounds for click on {node.step_id}")
            if not self.driver.click(bounds, button=button):
                raise RuntimeError(f"SendInput fallback failed for {node.step_id}")
        context["current_anchor"] = anchor
        context["current_bounds"] = self.driver.bounds_from(element, anchor)

    def _handle_type(self, node: ActionNode, context: Dict[str, object]) -> None:
        text = node.params.get("text")
        if text is None:
            raise RuntimeError("type step missing text parameter")
        anchor = node.params.get("anchor") or context.get("current_anchor")
        if anchor:
            self._handle_focus(ActionNode(step_id=node.step_id, type=ActionType.FOCUS, params={"anchor": anchor}), context)
        self.driver.type_text(str(text))

    def _handle_hotkey(self, node: ActionNode, context: Dict[str, object]) -> None:
        keys = node.params.get("keys")
        if not keys:
            raise RuntimeError("hotkey step missing keys")
        if isinstance(keys, str):
            keys = [keys]
        self.driver.hotkey([str(key) for key in keys])

    def _handle_select_text(self, node: ActionNode, context: Dict[str, object]) -> None:
        anchor = node.params.get("anchor")
        strategy = str(node.params.get("strategy", "semantic")).lower()
        if anchor:
            focus_node = ActionNode(step_id=node.step_id, type=ActionType.FOCUS, params={"anchor": anchor})
            self._handle_focus(focus_node, context)
            bounds = context.get("current_bounds") or anchor.get("bounds")
            if bounds:
                self.driver.click(bounds, button="left")
                if strategy in {"semantic", "double_click", "select"}:
                    self.driver.click(bounds, button="left")
        if strategy in {"all", "select_all"}:
            self.driver.hotkey(["ctrl", "a"])

    def _handle_copy(self, node: ActionNode, context: Dict[str, object]) -> None:
        keys = node.params.get("keys") or ("ctrl", "c")
        if isinstance(keys, (list, tuple)):
            chord = [str(key) for key in keys]
        else:
            chord = [str(keys)]
        self.driver.hotkey(chord)
        context["clipboard_ready"] = True

    def _handle_paste(self, node: ActionNode, context: Dict[str, object]) -> None:
        keys = node.params.get("keys") or ("ctrl", "v")
        if isinstance(keys, (list, tuple)):
            chord = [str(key) for key in keys]
        else:
            chord = [str(keys)]
        self.driver.hotkey(chord)

    def _handle_switch_tab(self, node: ActionNode, context: Dict[str, object]) -> None:
        direction = str(node.params.get("direction", "next")).lower()
        keys = node.params.get("keys")
        if not keys:
            keys = ["ctrl", "tab"] if direction != "previous" else ["ctrl", "shift", "tab"]
        chord = [str(key) for key in (keys if isinstance(keys, (list, tuple)) else [keys])]
        self.driver.hotkey(chord)
        if node.params.get("target"):
            context["current_tab"] = node.params["target"]

    def _handle_switch_window(self, node: ActionNode, context: Dict[str, object]) -> None:
        keys = node.params.get("keys") or ["alt", "tab"]
        chord = [str(key) for key in (keys if isinstance(keys, (list, tuple)) else [keys])]
        self.driver.hotkey(chord)
        if node.params.get("target"):
            context["focused_app"] = node.params["target"]

    def _handle_focus_app(self, node: ActionNode, context: Dict[str, object]) -> None:
        target = node.params.get("application")
        strategy = str(node.params.get("strategy", "title_match")).lower()
        if strategy == "hotkey":
            keys = node.params.get("keys") or ["alt", "tab"]
            chord = [str(key) for key in (keys if isinstance(keys, (list, tuple)) else [keys])]
            self.driver.hotkey(chord)
        context["focused_app"] = target

    def _handle_open_app(self, node: ActionNode, context: Dict[str, object]) -> None:
        application = node.params.get("application", "")
        context.setdefault("pending_launches", []).append(str(application))
        self.driver.action_log.append(f"launch-request:{application}")
        context["focused_app"] = application

    def _handle_navigate(self, node: ActionNode, context: Dict[str, object]) -> None:
        url = node.params.get("url")
        if not url:
            raise RuntimeError("navigate step missing url")
        method = str(node.params.get("method", "hotkey")).lower()
        if method in {"hotkey", "address_bar"}:
            self.driver.hotkey(["ctrl", "l"])
            self.driver.type_text(str(url))
            self.driver.hotkey(["enter"])
        context["last_navigation"] = url

    def _handle_scroll(self, node: ActionNode, context: Dict[str, object]) -> None:
        amount = int(node.params.get("amount", 1))
        direction = str(node.params.get("direction", "down"))
        anchor = node.params.get("anchor")
        if anchor:
            focus_node = ActionNode(step_id=node.step_id, type=ActionType.FOCUS, params={"anchor": anchor})
            self._handle_focus(focus_node, context)
        self.driver.scroll(amount, direction=direction)

    def _collect_diagnostics(self, node: ActionNode, context: Dict[str, object], error: str) -> None:
        anchor = context.get("current_anchor") or node.params.get("anchor") or {}
        record = self.driver.capture_diagnostics(anchor, error)
        self.diagnostics.append(
            FixStepRecord(step_id=node.step_id, anchor=anchor, error=error, timestamp=time.time())
        )
        context.setdefault("diagnostics", []).append(record)

    def execute(self, actions: Iterable[ActionNode], *, mode: ExecutionMode = ExecutionMode.ASSIST) -> list[ExecutionResult]:
        results: list[ExecutionResult] = []
        context: Dict[str, object] = {"mode": mode.value}
        for node in actions:
            if self._panic_triggered:
                results.append(
                    ExecutionResult(
                        ok=False,
                        message="execution aborted by panic",
                        step_id=node.step_id,
                        confirmation_required=False,
                    )
                )
                continue

            pre_ok, pre_message = self._ensure_conditions(node.preconditions, node, context, "pre")
            if not pre_ok:
                results.append(ExecutionResult(ok=False, message=pre_message, step_id=node.step_id))
                self.watchdog.trigger(pre_message)
                continue

            confirm_required = self._should_confirm(node, mode)
            if confirm_required:
                if not self.confirm_callback or not self.confirm_callback(node):
                    results.append(
                        ExecutionResult(
                            ok=False,
                            message="action not confirmed", step_id=node.step_id, confirmation_required=True
                        )
                    )
                    if mode in (ExecutionMode.SAFE, ExecutionMode.ASSIST):
                        self.watchdog.trigger("confirmation denied")
                    continue

            handler = self.handlers.get(node.type.value if isinstance(node.type, ActionType) else str(node.type))
            if not handler:
                if node.type in {ActionType.WAIT_TEXT, ActionType.WAIT_UIA}:
                    handler = self._default_wait_handler
                else:
                    message = f"no handler for action type {node.type}"
                    results.append(ExecutionResult(ok=False, message=message, step_id=node.step_id))
                    if mode == ExecutionMode.SAFE:
                        self.watchdog.trigger(message)
                    continue

            try:
                handler(node, context)
            except Exception as exc:  # pragma: no cover - defensive guard
                message = str(exc)
                results.append(ExecutionResult(ok=False, message=message, step_id=node.step_id))
                self._collect_diagnostics(node, context, message)
                self.trigger_panic(message)
                continue

            post_ok, post_message = self._ensure_conditions(node.postconditions, node, context, "post")
            if not post_ok:
                results.append(ExecutionResult(ok=False, message=post_message, step_id=node.step_id))
                self._collect_diagnostics(node, context, post_message)
                self.trigger_panic(post_message)
                continue

            self.executed.append(node.step_id)
            results.append(ExecutionResult(ok=True, message="", step_id=node.step_id, confirmation_required=confirm_required))
        return results


__all__ = [
    "ExecutionMode",
    "ExecutionResult",
    "Executor",
    "FixStepRecord",
    "SmartWaiter",
    "UIAutomationDriver",
    "Watchdog",
]
