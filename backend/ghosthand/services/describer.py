"""Natural-language to action-graph drafting helpers."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Sequence, Tuple

from .planner import (
    ActionGraph,
    ActionNode,
    ActionRegistry,
    ActionRisk,
    Condition,
    DEFAULT_REGISTRY,
)
from .semantic import SemanticClient

_CLAUSE_SPLIT_RE = re.compile(r"\b(?:then|and then|after that|afterwards|after|next|and)\b", re.I)
_ARTICLE_RE = re.compile(r"^(the|a|an)\s+", re.I)


@dataclass
class DraftCommentary:
    messages: List[str] = field(default_factory=list)


@dataclass
class DraftResult:
    graph: ActionGraph
    commentary: DraftCommentary
    confidence: float
    assumptions: List[str]


@dataclass
class IntentSpec:
    schema: str
    params: Dict[str, object] = field(default_factory=dict)
    preconditions: List[Condition] = field(default_factory=list)
    postconditions: List[Condition] = field(default_factory=list)
    risk: ActionRisk = ActionRisk.MEDIUM
    commentary: str | None = None


@dataclass
class ParseOutcome:
    intents: List[IntentSpec]
    commentary: List[str]
    assumptions: List[str]
    recognized_clauses: int
    total_clauses: int


class IntentParser:
    """Parse a natural-language goal into planner intent specs."""

    def __init__(
        self,
        goal: str,
        context: Dict[str, object],
        anchor_resolver: Callable[[str, Sequence[str]], Dict[str, object]],
    ) -> None:
        self.goal = goal
        self.context = context or {}
        self.anchor_resolver = anchor_resolver
        self.commentary: List[str] = []
        self.assumptions: List[str] = []
        self.intents: List[IntentSpec] = []
        self.total_clauses = 0
        self.recognized = 0
        self.last_anchor_desc: str | None = None
        self.last_destination: str | None = None

    def parse(self) -> ParseOutcome:
        for clause in self._split_clauses(self.goal):
            text = clause.strip()
            if not text:
                continue
            self.total_clauses += 1
            intents, recognized = self._interpret_clause(text)
            if recognized:
                self.recognized += 1
            else:
                intents.extend(self._fallback_wait(text))
            self.intents.extend(intents)
        return ParseOutcome(
            intents=self.intents,
            commentary=self.commentary,
            assumptions=self.assumptions,
            recognized_clauses=self.recognized,
            total_clauses=self.total_clauses,
        )

    def _split_clauses(self, goal: str) -> List[str]:
        normalized = re.sub(r"[,;]", " and ", goal)
        parts = [part.strip() for part in _CLAUSE_SPLIT_RE.split(normalized) if part.strip()]
        return parts if parts else [goal]

    def _interpret_clause(self, clause: str) -> Tuple[List[IntentSpec], bool]:
        lowered = clause.lower()
        handlers = [
            self._handle_open,
            self._handle_focus_app,
            self._handle_switch_tab,
            self._handle_switch_window,
            self._handle_navigate,
            self._handle_copy,
            self._handle_paste,
            self._handle_click,
            self._handle_type,
            self._handle_hotkey,
            self._handle_wait,
        ]
        for handler in handlers:
            intents = handler(clause, lowered)
            if intents:
                for intent in intents:
                    if intent.commentary:
                        self.commentary.append(intent.commentary)
                return intents, True
        return [], False

    def _fallback_wait(self, clause: str) -> List[IntentSpec]:
        message = f"Review needed for: '{clause}'. Added a pause for operator input."
        self.commentary.append(message)
        return [
            IntentSpec(
                schema="wait",
                params={"duration": 1.0, "reason": clause},
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]

    def _anchor(self, description: str, hints: Sequence[str] | None = None) -> Dict[str, object]:
        description = description.strip()
        anchors = self.context.get("anchors")
        if isinstance(anchors, dict):
            for key, payload in anchors.items():
                if str(key).lower() == description.lower():
                    data = dict(payload)
                    data.setdefault("description", description)
                    data.setdefault("origin", "context")
                    return data
        prompts = list(dict.fromkeys([description, *(hints or [])]))
        anchor = dict(self.anchor_resolver(description, prompts))
        anchor.setdefault("description", description)
        anchor.setdefault("origin", "nlp")
        return anchor

    def _clean_target(self, text: str) -> str:
        cleaned = text.strip()
        cleaned = _ARTICLE_RE.sub("", cleaned)
        cleaned = re.split(r"\b(?:and|then|after|next)\b", cleaned, maxsplit=1)[0]
        return cleaned.strip().strip('.')

    def _extract_target(
        self,
        clause: str,
        *,
        verbs: Sequence[str] = (),
        prepositions: Sequence[str] = ("to", "into", "in", "on", "onto", "for", "at"),
    ) -> str | None:
        lowered_clause = clause.lower()
        for verb in verbs:
            match = re.search(rf"{verb}\\s+(?P<object>.+)", clause, re.I)
            if match:
                return self._clean_target(match.group("object"))
        for prep in prepositions:
            match = re.search(rf"{prep}\\s+(?P<object>.+)", clause, re.I)
            if match:
                return self._clean_target(match.group("object"))
        for verb in verbs:
            needle = verb.lower()
            position = lowered_clause.find(needle)
            if position >= 0:
                raw = clause[position + len(verb) :]
                cleaned = self._clean_target(raw)
                if cleaned:
                    return cleaned
        return None

    def _extract_quoted_text(self, clause: str) -> str | None:
        match = re.search(r'"([^"\\]*(?:\\.[^"\\]*)*)"', clause)
        if match:
            return match.group(1)
        match = re.search(r"'([^'\\]*(?:\\.[^'\\]*)*)'", clause)
        if match:
            return match.group(1)
        return None

    def _default_application(self) -> str | None:
        apps = self.context.get("apps")
        if isinstance(apps, list) and apps:
            return str(apps[0])
        return None

    def _handle_open(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(open|launch|start)\b", lowered):
            return []
        target = self._extract_target(clause, verbs=("open", "launch", "start")) or self._default_application()
        if not target:
            target = "target application"
            self.assumptions.append("Assuming a generic application launch due to missing target.")
        message = f"Launch {target}"
        return [
            IntentSpec(
                schema="open_app",
                params={"application": target},
                commentary=message,
                risk=ActionRisk.MEDIUM,
                postconditions=[
                    Condition(name="application_started", description=f"{target} reports a running process"),
                ],
            )
        ]

    def _handle_focus_app(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(focus|return|bring|switch)\b", lowered):
            return []
        if "tab" in lowered:
            return []
        if "window" not in lowered and "app" not in lowered and "document" not in lowered:
            return []
        target = self._extract_target(clause, verbs=("focus", "return", "bring")) or self._extract_target(clause)
        if not target:
            target = self.last_destination or "previous window"
            self.assumptions.append(
                "No explicit window specified; falling back to the most recent destination for focusing."
            )
        message = f"Focus application window: {target}"
        return [
            IntentSpec(
                schema="focus_app",
                params={"application": target},
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]

    def _handle_switch_tab(self, clause: str, lowered: str) -> List[IntentSpec]:
        if "tab" not in lowered:
            return []
        if not re.search(r"\b(switch|move|change|jump)\b", lowered):
            return []
        direction = "next"
        if any(token in lowered for token in ("previous", "back", "left")):
            direction = "previous"
        elif "right" in lowered:
            direction = "next"
        target = self._extract_target(clause)
        params: Dict[str, object] = {"direction": direction}
        if target and target.lower() not in {"tab", "next tab", "previous tab"}:
            params["target"] = target
        else:
            self.assumptions.append("Switching tab without an explicit label; defaulting to direction only.")
        message = "Switch browser/application tab"
        if "target" in params:
            message = f"Switch to tab '{params['target']}'"
        return [
            IntentSpec(
                schema="switch_tab",
                params=params,
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]

    def _handle_switch_window(self, clause: str, lowered: str) -> List[IntentSpec]:
        if "window" not in lowered and "document" not in lowered:
            return []
        if not re.search(r"\b(switch|go|jump|cycle)\b", lowered):
            return []
        target = self._extract_target(clause)
        if not target:
            target = self.last_destination or "next window"
            self.assumptions.append(
                "Switching window without label; relying on most recent destination context."
            )
        params: Dict[str, object] = {"target": target}
        message = f"Switch window to {target}"
        return [
            IntentSpec(
                schema="switch_window",
                params=params,
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]

    def _handle_navigate(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(navigate|go to|visit|open)\b", lowered):
            return []
        target = self._extract_target(clause, verbs=("navigate", "go", "visit"))
        if not target:
            return []
        if not re.search(r"(http|\.com|\.net|\.org|page|screen)", target, re.I):
            return []
        message = f"Navigate to {target}"
        return [
            IntentSpec(
                schema="navigate",
                params={"url": target},
                commentary=message,
                risk=ActionRisk.MEDIUM,
            )
        ]

    def _handle_copy(self, clause: str, lowered: str) -> List[IntentSpec]:
        if "copy" not in lowered and "grab" not in lowered and "collect" not in lowered:
            return []
        target = self._extract_target(clause, verbs=("copy", "grab", "collect"))
        pronouns = {"it", "them", "this", "that"}
        if not target or target.lower() in pronouns:
            if self.last_anchor_desc:
                target = self.last_anchor_desc
                self.assumptions.append(
                    "Interpreting copy request as operating on the most recently referenced item."
                )
            else:
                target = "current selection"
                self.assumptions.append(
                    "No target to copy; assuming the user already highlighted the desired content."
                )
        anchor = self._anchor(target, hints=[target]) if target != "current selection" else {}
        message = f"Copy {target}"
        intents: List[IntentSpec] = []
        if anchor:
            intents.append(
                IntentSpec(
                    schema="select_text",
                    params={"anchor": anchor, "strategy": "semantic"},
                    commentary=f"Select {target}",
                    risk=ActionRisk.LOW,
                )
            )
            self.last_anchor_desc = target
        intents.append(
            IntentSpec(
                schema="copy",
                params={"source": target if target else "selection"},
                commentary=message,
                risk=ActionRisk.LOW,
                preconditions=[
                    Condition(name="selection_active", description="Desired content is highlighted"),
                ],
            )
        )
        return intents

    def _handle_paste(self, clause: str, lowered: str) -> List[IntentSpec]:
        if "paste" not in lowered and "insert" not in lowered:
            return []
        target = self._extract_target(clause, verbs=("paste", "insert"))
        pronouns = {"it", "them", "this", "that"}
        if not target or target.lower() in pronouns:
            target = self.last_destination or "destination"
            self.assumptions.append("No explicit paste target; relying on previous destination focus.")
        else:
            self.last_destination = target
        intents: List[IntentSpec] = []
        normalized_target = target.lower()
        if any(token in normalized_target for token in ("document", "doc", "sheet", "note")):
            intents.append(
                IntentSpec(
                    schema="switch_window",
                    params={"target": target},
                    commentary=f"Focus destination window: {target}",
                    risk=ActionRisk.LOW,
                )
            )
        intents.append(
            IntentSpec(
                schema="paste",
                params={"destination": target},
                commentary=f"Paste clipboard into {target}",
                risk=ActionRisk.LOW,
                preconditions=[
                    Condition(name="clipboard_ready", description="Recent copy operation succeeded"),
                ],
            )
        )
        return intents

    def _handle_click(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(click|press|select|choose)\b", lowered):
            return []
        target = self._extract_target(clause, verbs=("click", "press", "select", "choose")) or clause
        anchor = self._anchor(target, hints=[target])
        message = f"Click {target}"
        self.last_anchor_desc = target
        return [
            IntentSpec(
                schema="find",
                params={"anchor": anchor},
                commentary=f"Find {target}",
                risk=ActionRisk.LOW,
            ),
            IntentSpec(
                schema="click",
                params={"anchor": anchor, "button": "left"},
                commentary=message,
                risk=ActionRisk.MEDIUM,
            ),
        ]

    def _handle_type(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(type|enter|fill|write)\b", lowered):
            return []
        text_payload = self._extract_quoted_text(clause) or self._extract_target(clause, verbs=("type", "enter", "fill", "write"))
        if not text_payload:
            fallback = self.context.get("inputs", {}).get("text") if isinstance(self.context.get("inputs"), dict) else None
            if fallback:
                text_payload = str(fallback)
                self.assumptions.append("Using provided context text payload for typing step.")
            else:
                text_payload = ""
        message = f"Type '{text_payload}'" if text_payload else "Type text"
        return [
            IntentSpec(
                schema="type",
                params={"text": text_payload, "clear": True},
                commentary=message,
                risk=ActionRisk.LOW,
                preconditions=[
                    Condition(name="field_focused", description="Target field is ready for typing"),
                ],
            )
        ]

    def _extract_keys(self, lowered: str) -> List[str]:
        if "enter" in lowered or "return" in lowered:
            return ["enter"]
        if "escape" in lowered or "esc" in lowered:
            return ["esc"]
        if "tab" in lowered:
            return ["tab"]
        if "ctrl" in lowered and "v" in lowered:
            return ["ctrl", "v"]
        if "ctrl" in lowered and "c" in lowered:
            return ["ctrl", "c"]
        if "ctrl" in lowered and "a" in lowered:
            return ["ctrl", "a"]
        return []

    def _handle_hotkey(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(press|hit|trigger)\b", lowered):
            return []
        keys = self._extract_keys(lowered)
        if not keys:
            return []
        message = f"Press {' + '.join(keys).upper()}"
        return [
            IntentSpec(
                schema="hotkey",
                params={"keys": keys},
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]

    def _handle_wait(self, clause: str, lowered: str) -> List[IntentSpec]:
        if not re.search(r"\b(wait|pause|sleep|hold on)\b", lowered):
            return []
        duration_match = re.search(r"(\d+(?:\.\d+)?)\s*(s|sec|seconds)", lowered)
        duration = float(duration_match.group(1)) if duration_match else 1.0
        message = f"Wait for {duration} seconds"
        return [
            IntentSpec(
                schema="wait",
                params={"duration": duration},
                commentary=message,
                risk=ActionRisk.LOW,
            )
        ]


class DescribeDraftEngine:
    """Converts natural-language intents into structured action graphs."""

    def __init__(
        self,
        *,
        registry: ActionRegistry | None = None,
        semantic_client: SemanticClient | None = None,
    ) -> None:
        self.registry = registry or DEFAULT_REGISTRY
        self.semantic = semantic_client or SemanticClient(enabled=False)

    def _anchor_payload(
        self,
        description: str,
        *,
        context: Dict[str, object],
        prompts: Sequence[str],
    ) -> Dict[str, object]:
        screenshot = context.get("screenshot") if isinstance(context, dict) else None
        matches = self.semantic.match(screenshot, prompts)
        if matches:
            best = matches[0]
            return {
                "description": description,
                "semantic_label": best.label,
                "confidence": best.confidence,
            }
        return {"description": description}

    def describe(self, goal: str, *, context: Dict[str, object] | None = None) -> DraftResult:
        context = context or {}
        resolver = lambda description, hints=(): self._anchor_payload(
            description,
            context=context,
            prompts=list(dict.fromkeys([description, *hints])),
        )
        parser = IntentParser(goal, context, resolver)
        outcome = parser.parse()
        graph = ActionGraph()
        for index, intent in enumerate(outcome.intents, start=1):
            schema = self.registry.get(intent.schema)
            step_id = f"draft_{index:02d}"
            node: ActionNode = schema.instantiate(step_id, params=intent.params)
            if intent.preconditions:
                node.preconditions.extend(intent.preconditions)
            if intent.postconditions:
                node.postconditions.extend(intent.postconditions)
            node.risk = intent.risk
            graph.add(node)
        confidence = 0.0
        if outcome.total_clauses:
            confidence = min(1.0, outcome.recognized_clauses / outcome.total_clauses)
        commentary = DraftCommentary(messages=outcome.commentary)
        return DraftResult(
            graph=graph,
            commentary=commentary,
            confidence=confidence,
            assumptions=outcome.assumptions,
        )


__all__ = ["DescribeDraftEngine", "DraftCommentary", "DraftResult"]
