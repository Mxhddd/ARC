"""Overlay rendering façade with Windows-specific hooks."""
from __future__ import annotations

import importlib
import importlib.util
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple


@dataclass
class OverlayBox:
    label: str
    bounds: Tuple[int, int, int, int]
    score: float
    color: Tuple[int, int, int] = (0, 255, 0)


@dataclass
class OverlayFrame:
    boxes: List[OverlayBox] = field(default_factory=list)
    banner: Optional[str] = None
    dimmed: bool = False
    capture_modifier: str = "ctrl"


class _BaseOverlayBackend:
    def draw(self, frame: OverlayFrame) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError


class _MemoryOverlayBackend(_BaseOverlayBackend):
    def __init__(self) -> None:
        self.history: List[OverlayFrame] = []

    def draw(self, frame: OverlayFrame) -> None:
        snapshot = OverlayFrame(
            boxes=[OverlayBox(box.label, box.bounds, box.score, box.color) for box in frame.boxes],
            banner=frame.banner,
            dimmed=frame.dimmed,
            capture_modifier=frame.capture_modifier,
        )
        self.history.append(snapshot)

    def close(self) -> None:
        pass


class _PySideOverlayBackend(_BaseOverlayBackend):
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Native overlay backend is only supported on Windows")
        if importlib.util.find_spec("PySide6") is None:
            raise RuntimeError("PySide6 is required for the native overlay backend")
        self._QtWidgets = importlib.import_module("PySide6.QtWidgets")
        self._QtCore = importlib.import_module("PySide6.QtCore")
        self._QtGui = importlib.import_module("PySide6.QtGui")
        self._app = self._QtWidgets.QApplication.instance() or self._QtWidgets.QApplication([])

        class _OverlayWidget(self._QtWidgets.QWidget):  # type: ignore[misc]
            def __init__(widget_self) -> None:
                super().__init__()
                widget_self._frame = OverlayFrame()

            def update_frame(widget_self, frame: OverlayFrame) -> None:
                widget_self._frame = frame
                widget_self.update()

            def paintEvent(widget_self, event):  # pragma: no cover - GUI rendering
                painter = self._QtGui.QPainter(widget_self)
                painter.setRenderHint(self._QtGui.QPainter.Antialiasing)
                rect = widget_self.rect()
                if widget_self._frame.dimmed:
                    painter.fillRect(rect, self._QtGui.QColor(0, 0, 0, 160))
                banner = widget_self._frame.banner
                if banner:
                    painter.fillRect(0, 0, rect.width(), 36, self._QtGui.QColor(22, 163, 74, 200))
                    painter.setPen(self._QtGui.QColor(255, 255, 255))
                    painter.setFont(self._QtGui.QFont("Segoe UI", 11, self._QtGui.QFont.Bold))
                    painter.drawText(16, 24, banner)
                for box in widget_self._frame.boxes:
                    color = self._QtGui.QColor(*box.color)
                    pen = self._QtGui.QPen(color)
                    pen.setWidth(3)
                    painter.setPen(pen)
                    painter.setBrush(self._QtGui.Qt.NoBrush)
                    x1, y1, x2, y2 = box.bounds
                    painter.drawRect(x1, y1, x2 - x1, y2 - y1)
                    label_rect = self._QtCore.QRect(x1, max(0, y1 - 24), 220, 20)
                    painter.fillRect(label_rect, self._QtGui.QColor(color.red(), color.green(), color.blue(), 180))
                    painter.setPen(self._QtGui.QColor(15, 23, 42))
                    painter.setFont(self._QtGui.QFont("Segoe UI", 9, self._QtGui.QFont.Medium))
                    painter.drawText(label_rect, self._QtCore.Qt.AlignLeft | self._QtCore.Qt.AlignVCenter, f"{box.label} ({box.score:.2f})")
                painter.end()

        self._window = _OverlayWidget()
        self._window.setWindowFlags(
            self._QtCore.Qt.WindowStaysOnTopHint
            | self._QtCore.Qt.FramelessWindowHint
            | self._QtCore.Qt.Tool
        )
        self._window.setAttribute(self._QtCore.Qt.WA_TranslucentBackground)
        self._window.setAttribute(self._QtCore.Qt.WA_TransparentForMouseEvents)
        self._window.showFullScreen()
        self._window.raise_()

    def draw(self, frame: OverlayFrame) -> None:
        if hasattr(self, "_window"):
            self._window.update_frame(frame)
            self._app.processEvents()

    def close(self) -> None:
        if hasattr(self, "_window"):
            self._window.close()


class OverlayRenderer:
    """High-level overlay manager fulfilling UX requirements."""

    def __init__(self, backend: Optional[str] = None) -> None:
        self.capture_modifier = "ctrl"
        self._backend = self._resolve_backend(backend)
        self._frame = OverlayFrame(capture_modifier=self.capture_modifier)

    def _resolve_backend(self, backend: Optional[str]) -> _BaseOverlayBackend:
        if backend == "memory" or backend is None and sys.platform != "win32":
            return _MemoryOverlayBackend()
        if backend == "native":
            return _PySideOverlayBackend()
        if backend is None:
            try:
                return _PySideOverlayBackend()
            except RuntimeError:
                return _MemoryOverlayBackend()
        raise ValueError(f"Unknown overlay backend: {backend}")

    def show_boxes(self, boxes: Sequence[OverlayBox], *, banner: Optional[str] = None) -> None:
        self._frame.boxes = list(boxes)
        self._frame.banner = banner
        self._frame.dimmed = False
        self._frame.capture_modifier = self.capture_modifier
        self._backend.draw(self._frame)

    def show_banner(self, banner: str) -> None:
        self._frame.banner = banner
        self._backend.draw(self._frame)

    def clear(self) -> None:
        self._frame.boxes.clear()
        self._frame.banner = None
        self._frame.dimmed = False
        self._backend.draw(self._frame)

    def set_passthrough_modifier(self, modifier: str) -> None:
        self.capture_modifier = modifier
        self._frame.capture_modifier = modifier
        self._backend.draw(self._frame)

    def panic(self, message: str | None = None) -> None:
        self._frame.dimmed = True
        if message:
            self._frame.banner = message
        self._backend.draw(self._frame)

    def history(self) -> List[OverlayFrame]:
        if isinstance(self._backend, _MemoryOverlayBackend):
            return list(self._backend.history)
        return [self._frame]

    def close(self) -> None:
        self._backend.close()


__all__ = ["OverlayBox", "OverlayFrame", "OverlayRenderer"]
