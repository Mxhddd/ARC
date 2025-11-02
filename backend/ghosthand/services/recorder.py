"""Event recording pipeline for GhostHand."""
from __future__ import annotations

import ctypes
import json
import re
from ctypes import wintypes
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from ..config import RECIPES_DIR
from .anchors import AnchorCandidate
from .perception import PerceptionInput, PerceptionPipeline

try:  # pragma: no cover - optional dependency
    from pynput import keyboard, mouse
except ImportError:  # pragma: no cover - gracefully degrade
    keyboard = None
    mouse = None

try:  # pragma: no cover - optional dependency
    import mss
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover - degrade on non-desktop test environments
    mss = None
    np = None
    Image = None


@dataclass
class Event:
    """Represents a raw input event captured while teaching a recipe."""

    timestamp: datetime
    type: str
    payload: dict


@dataclass
class Step:
    """High-level automation step produced by the recorder."""

    kind: str
    metadata: dict
    anchors: List[AnchorCandidate] = field(default_factory=list)

    def serialize(self) -> dict:
        return {
            "kind": self.kind,
            "metadata": self.metadata,
            "anchors": [
                {
                    "candidate_id": anchor.candidate_id,
                    "bounds": anchor.bounds,
                    "evidence": anchor.evidence.__dict__,
                    "sources": sorted(anchor.sources),
                    "metadata": anchor.metadata,
                }
                for anchor in self.anchors
            ],
        }


@dataclass
class RecipeDraft:
    """Serializable recorder output persisted as ``.ghosthand.json``."""

    name: str
    version: str
    steps: List[dict]
    created_at: datetime
    parameters: dict[str, str]
    metadata: dict

    def to_json(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "created_at": self.created_at.isoformat(),
            "parameters": self.parameters,
            "steps": self.steps,
            "metadata": self.metadata,
        }


class EventClassifier:
    """Trivial heuristic classifier for turning events into steps.

    The production system would rely on richer signal processing.  For the
    purposes of the reference implementation we keep a minimal
    deterministic pipeline so the recorder is testable and predictable.
    """

    CLICK_TYPES = {"mouse_click"}
    TYPING_TYPES = {"text_input"}

    def classify_event(self, event: Event) -> Step | None:
        if event.type in self.CLICK_TYPES:
            return Step(
                kind="click",
                metadata={"button": event.payload.get("button", "left"), "position": event.payload.get("position")},
            )
        if event.type in self.TYPING_TYPES:
            return Step(kind="type", metadata={"text": event.payload.get("text", "")})
        if event.type == "wait":
            return Step(kind="wait", metadata={"duration": event.payload.get("duration", 0)})
        return None

    def classify(self, events: Sequence[Event]) -> List[Step]:
        steps: List[Step] = []
        for event in events:
            step = self.classify_event(event)
            if step:
                steps.append(step)
        return steps


class Recorder:
    """Recorder that fuses perception data into automation steps."""

    def __init__(
        self,
        classifier: EventClassifier | None = None,
        perception: PerceptionPipeline | None = None,
    ) -> None:
        self.classifier = classifier or EventClassifier()
        self.perception = perception or PerceptionPipeline()
        self._events: List[Event] = []

    def record(self, event_type: str, **payload) -> None:
        self._events.append(Event(timestamp=datetime.utcnow(), type=event_type, payload=payload))

    def _build_perception_input(self, event: Event) -> PerceptionInput:
        payload = dict(event.payload)
        handle = payload.get("handle")
        position = payload.get("position")
        screenshot = payload.get("screenshot")
        templates = payload.get("templates") or []
        languages = payload.get("languages") or ("eng",)
        prompts = payload.get("prompts") or ()
        return PerceptionInput(
            handle=handle,
            position=tuple(position) if position else None,
            screenshot=screenshot,
            templates=templates,
            languages=tuple(languages),
            prompts=tuple(prompts),
            payload=payload,
        )

    def flush(self) -> List[Step]:
        steps: List[Step] = []
        for event in self._events:
            step = self.classifier.classify_event(event)
            if not step:
                continue
            perception_input = self._build_perception_input(event)
            anchors = self.perception.observe(perception_input)
            step.anchors.extend(anchors)
            steps.append(step)
        self._events.clear()
        return steps

    def snapshot(self) -> List[Event]:
        return list(self._events)

    @staticmethod
    def _slugify(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower())
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug or "recipe"

    def build_draft(
        self,
        name: str,
        *,
        version: str = "0.1",
        metadata: Optional[dict] = None,
        parameters: Optional[dict[str, str]] = None,
    ) -> RecipeDraft:
        steps = [step.serialize() for step in self.flush()]
        metadata = metadata or {}
        parameters = parameters or self._infer_parameters(steps)
        return RecipeDraft(
            name=name,
            version=version,
            steps=steps,
            parameters=parameters,
            created_at=datetime.utcnow(),
            metadata=metadata,
        )

    def persist_draft(
        self,
        name: str,
        *,
        version: str = "0.1",
        metadata: Optional[dict] = None,
        parameters: Optional[dict[str, str]] = None,
        directory: Path | None = None,
        draft: RecipeDraft | None = None,
    ) -> Path:
        directory = directory or RECIPES_DIR
        directory.mkdir(parents=True, exist_ok=True)
        draft = draft or self.build_draft(name, version=version, metadata=metadata, parameters=parameters)
        slug = self._slugify(name)
        path = directory / f"{slug}.ghosthand.json"
        with path.open("w", encoding="utf-8") as handle:
            json.dump(draft.to_json(), handle, indent=2)
        return path

    def _infer_parameters(self, steps: List[dict]) -> dict[str, str]:
        params: dict[str, str] = {}
        for step in steps:
            if step.get("kind") != "type":
                continue
            text = step.get("metadata", {}).get("text")
            if not isinstance(text, str):
                continue
            if "${" in text:
                matches = re.findall(r"\$\{([^}]+)\}", text)
                for match in matches:
                    params.setdefault(match, "")
        return params


@dataclass
class LiveRecorderOptions:
    """Configuration for :class:`LiveRecorder`."""

    capture_radius: int = 200
    ocr_languages: Sequence[str] = ("eng",)
    vision_templates: Sequence[Tuple[str, object]] = ()
    semantic_prompts: Sequence[str] = ()


class _ScreenCapture:
    """Lightweight DXGI/MSS screen grabber."""

    def __init__(self) -> None:
        self._mss = mss.mss() if mss else None

    def grab(self, position: Tuple[int, int], radius: int) -> Optional[object]:
        if not self._mss or not np:
            return None
        x, y = position
        monitor = {
            "left": max(0, x - radius),
            "top": max(0, y - radius),
            "width": radius * 2,
            "height": radius * 2,
        }
        shot = self._mss.grab(monitor)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        return np.array(image)


class LiveRecorder:
    """Live automation recorder integrating UIA, OCR, and vision backends."""

    def __init__(
        self,
        *,
        perception: Optional[PerceptionPipeline] = None,
        options: Optional[LiveRecorderOptions] = None,
    ) -> None:
        if sys.platform != "win32":  # pragma: no cover - environment guard
            raise RuntimeError("Live recorder is only available on Windows hosts")
        if keyboard is None or mouse is None:
            raise RuntimeError(
                "pynput is required for live recording. Install the optional desktop dependencies."
            )
        self._options = options or LiveRecorderOptions()
        self._pipeline = perception or PerceptionPipeline()
        self._recorder = Recorder(perception=self._pipeline)
        self._screen = _ScreenCapture()
        self._mouse_listener: Optional[mouse.Listener] = None
        self._keyboard_listener: Optional[keyboard.Listener] = None
        self._text_buffer: List[str] = []
        self._lock = threading.Lock()

    @staticmethod
    def _handle_from_point(position: Tuple[int, int]) -> Optional[int]:
        if sys.platform != "win32":  # pragma: no cover - safety guard
            return None
        x, y = map(int, position)
        point = wintypes.POINT(x, y)
        user32 = ctypes.windll.user32
        if hasattr(user32, "SetThreadDpiAwarenessContext"):
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        hwnd = user32.WindowFromPoint(point)
        return int(hwnd) if hwnd else None

    def _record_click(self, position: Tuple[int, int], button: str) -> None:
        screenshot = self._screen.grab(position, self._options.capture_radius)
        handle = self._handle_from_point(position)
        payload = {
            "button": button,
            "position": position,
            "handle": handle,
            "screenshot": screenshot,
            "templates": tuple(self._options.vision_templates),
            "languages": tuple(self._options.ocr_languages),
            "prompts": tuple(self._options.semantic_prompts),
        }
        self._recorder.record("mouse_click", **payload)

    def _flush_text_buffer(self) -> None:
        if not self._text_buffer:
            return
        text = "".join(self._text_buffer)
        self._text_buffer.clear()
        self._recorder.record("text_input", text=text)

    def _handle_mouse_event(self, x, y, button, pressed) -> None:  # pragma: no cover - interactive
        if not pressed:
            return
        with self._lock:
            self._flush_text_buffer()
            self._record_click((x, y), getattr(button, "name", str(button)))

    def _handle_keyboard_event(self, key) -> None:  # pragma: no cover - interactive
        try:
            char = key.char  # type: ignore[attr-defined]
        except AttributeError:
            char = None
        with self._lock:
            if char and char.isprintable():
                self._text_buffer.append(char)
            elif key == keyboard.Key.enter:
                self._text_buffer.append("\n")
            elif key == keyboard.Key.backspace and self._text_buffer:
                self._text_buffer.pop()
            else:
                # treat as hotkey input
                self._flush_text_buffer()
                self._recorder.record(
                    "hotkey",
                    keys=[str(key)],
                )

    def start(self) -> None:
        if self._mouse_listener or self._keyboard_listener:
            return
        self._mouse_listener = mouse.Listener(on_click=self._handle_mouse_event)
        self._keyboard_listener = keyboard.Listener(on_press=self._handle_keyboard_event)
        self._mouse_listener.start()
        self._keyboard_listener.start()

    def stop(self) -> None:
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener = None
        if self._keyboard_listener:
            self._keyboard_listener.stop()
            self._keyboard_listener = None
        with self._lock:
            self._flush_text_buffer()

    def record_for(self, seconds: float) -> List[Step]:  # pragma: no cover - interactive
        self.start()
        time.sleep(seconds)
        self.stop()
        return self._recorder.flush()

    def flush(self) -> List[Step]:
        with self._lock:
            self._flush_text_buffer()
        return self._recorder.flush()


__all__ = ["Event", "Step", "EventClassifier", "Recorder", "LiveRecorder", "LiveRecorderOptions"]
