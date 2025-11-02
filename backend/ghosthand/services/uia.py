"""Windows UI Automation helpers."""
from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple


@dataclass
class UIAElementSnapshot:
    """Serializable snapshot of an Automation element."""

    name: str
    control_type: str
    automation_id: Optional[str]
    bounding_rectangle: Tuple[int, int, int, int]
    patterns: Sequence[str]
    path: Sequence[str]


class UIANotAvailableError(RuntimeError):
    pass


class _BaseBackend:
    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:  # pragma: no cover - abstract
        raise NotImplementedError

    def capture_from_point(self, point: Tuple[int, int]) -> UIAElementSnapshot:  # pragma: no cover - abstract
        raise NotImplementedError


class _AutomationBackend(_BaseBackend):
    def __init__(self) -> None:
        module = importlib.import_module("uiautomation")
        self._uia = module

    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:
        element = self._uia.ElementFromHandle(handle)
        rect = element.BoundingRectangle
        path = [str(item) for item in element.GetRuntimeId()]
        patterns = [pattern.Name for pattern in element.GetSupportedPatterns()]
        return UIAElementSnapshot(
            name=element.Name,
            control_type=str(element.ControlTypeName),
            automation_id=element.AutomationId,
            bounding_rectangle=(rect.left, rect.top, rect.right, rect.bottom),
            patterns=patterns,
            path=path,
        )

    def capture_from_point(self, point: Tuple[int, int]) -> UIAElementSnapshot:
        element = self._uia.ElementFromPoint(self._uia.Point(point[0], point[1]))
        rect = element.BoundingRectangle
        path = [str(item) for item in element.GetRuntimeId()]
        patterns = [pattern.Name for pattern in element.GetSupportedPatterns()]
        return UIAElementSnapshot(
            name=element.Name,
            control_type=str(element.ControlTypeName),
            automation_id=element.AutomationId,
            bounding_rectangle=(rect.left, rect.top, rect.right, rect.bottom),
            patterns=patterns,
            path=path,
        )


class _PywinautoBackend(_BaseBackend):
    def __init__(self) -> None:
        application_module = importlib.import_module("pywinauto.application")
        self._application = application_module.Application(backend="uia")
        self._handle_props = importlib.import_module("pywinauto.handleprops")

    def _element_info(self, handle: int):
        return self._handle_props.generic_handle_props(handle)

    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:
        props = self._element_info(handle)
        rect = props["rectangle"]
        path = [props.get("class_name", ""), props.get("friendly_class_name", "")]
        return UIAElementSnapshot(
            name=props.get("name", ""),
            control_type=props.get("friendly_class_name", ""),
            automation_id=props.get("automation_id"),
            bounding_rectangle=(rect.left, rect.top, rect.right, rect.bottom),
            patterns=props.get("patterns", []),
            path=[item for item in path if item],
        )

    def capture_from_point(self, point: Tuple[int, int]) -> UIAElementSnapshot:
        hwnd = self._handle_props.point_to_handle(point)
        return self.capture_from_handle(hwnd)


class _MemoryBackend(_BaseBackend):
    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:
        raise UIANotAvailableError("UI Automation backend is not available in this environment")

    def capture_from_point(self, point: Tuple[int, int]) -> UIAElementSnapshot:
        raise UIANotAvailableError("UI Automation backend is not available in this environment")


class UIAutomationClient:
    """Facade that resolves the best available UI Automation backend."""

    def __init__(self, backend: Optional[str] = None) -> None:
        self._backend = self._resolve_backend(backend)

    def _resolve_backend(self, backend: Optional[str]) -> _BaseBackend:
        if backend == "uiautomation":
            return _AutomationBackend()
        if backend == "pywinauto":
            return _PywinautoBackend()
        if backend == "memory":
            return _MemoryBackend()
        for candidate in ("uiautomation", "pywinauto"):
            if importlib.util.find_spec(candidate):
                return self._resolve_backend(candidate)
        return _MemoryBackend()

    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:
        return self._backend.capture_from_handle(handle)

    def capture_from_point(self, point: Tuple[int, int]) -> UIAElementSnapshot:
        return self._backend.capture_from_point(point)


__all__ = ["UIAElementSnapshot", "UIANotAvailableError", "UIAutomationClient"]
