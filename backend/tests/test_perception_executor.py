import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ghosthand.services.perception import PerceptionInput, PerceptionPipeline
from ghosthand.services.semantic import SemanticMatch
from ghosthand.services.uia import UIAElementSnapshot
from ghosthand.services.ocr import OCRSpan
from ghosthand.services.executor import Executor, ExecutionMode, UIAutomationDriver
from ghosthand.services.planner import ActionNode, ActionType
from ghosthand.services.scheduler import Scheduler


class FakeUIA:
    def __init__(self) -> None:
        self.last_handle = None

    def capture_from_handle(self, handle: int) -> UIAElementSnapshot:
        self.last_handle = handle
        return UIAElementSnapshot(
            name="Save",
            control_type="Button",
            automation_id="SaveButton",
            bounding_rectangle=(10, 10, 40, 40),
            patterns=["Invoke"],
            path=["Window", "Button"],
        )

    def capture_from_point(self, point):
        raise AssertionError("point capture should not be called when handle is available")


class FakeOCR:
    def __init__(self) -> None:
        self.languages = None

    def recognize(self, image, languages):
        self.languages = tuple(languages)
        return [OCRSpan(text="Save", confidence=0.95, bounds=(8, 8, 42, 42))]


class FakeVision:
    def match(self, image, templates):
        class Match:
            def __init__(self) -> None:
                self.label = "save"
                self.confidence = 0.88

                self.bounds = (12, 12, 36, 36)

        return [Match()]


class FakeSemantic:
    def match(self, screenshot, prompts):
        return [SemanticMatch(label=prompts[0] if prompts else "save", confidence=0.91)]


def test_perception_pipeline_merges_sources():
    pipeline = PerceptionPipeline(
        uia_client=FakeUIA(),
        ocr_client=FakeOCR(),
        vision_client=FakeVision(),
        semantic_client=FakeSemantic(),
    )
    request = PerceptionInput(
        handle=123,
        screenshot="image",
        templates=[("save", "template")],
        languages=("eng", "es"),
        prompts=("Save",),
    )
    candidates = pipeline.observe(request)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.metadata["handle"] == 123
    assert "tree" in candidate.sources
    assert "text" in candidate.sources
    assert "semantic" in candidate.sources
    assert candidate.evidence.text > 0


class DummyDriver(UIAutomationDriver):
    def __init__(self, *, fail_click: bool = False) -> None:
        self.action_log = []
        self.fail_click = fail_click

    def find_element(self, anchor):
        return None

    def bounds_from(self, element, anchor):
        return anchor.get("bounds", (0, 0, 0, 0))

    def invoke(self, element, anchor, button="left") -> bool:
        return False

    def click(self, bounds, *, button="left") -> bool:
        self.action_log.append(("click", bounds, button))
        return not self.fail_click

    def type_text(self, text: str) -> None:
        self.action_log.append(("type", text))

    def hotkey(self, keys):
        self.action_log.append(("hotkey", tuple(keys)))

    def capture_diagnostics(self, anchor, error):
        record = {"anchor": anchor, "error": error}
        self.action_log.append(("diagnostic", error))
        return record


def test_executor_click_fallback_records_actions():
    driver = DummyDriver()
    executor = Executor(driver=driver)
    node = ActionNode(step_id="click_save", type=ActionType.CLICK, params={"anchor": {"bounds": (0, 0, 10, 10)}})
    results = executor.execute([node], mode=ExecutionMode.FULL)
    assert results[0].ok is True
    assert ("click", (0, 0, 10, 10), "left") in driver.action_log


def test_executor_captures_diagnostics_on_failure():
    driver = DummyDriver(fail_click=True)
    executor = Executor(driver=driver)
    node = ActionNode(step_id="click_fail", type=ActionType.CLICK, params={"anchor": {"bounds": (0, 0, 10, 10)}})
    results = executor.execute([node], mode=ExecutionMode.FULL)
    assert results[0].ok is False
    assert executor.diagnostics
    assert any(entry.error for entry in executor.diagnostics)


def test_scheduler_persists_jobs(tmp_path):
    storage = tmp_path / "sched.json"
    scheduler = Scheduler(storage_path=storage)
    run_at = datetime.utcnow() + timedelta(minutes=1)
    job_id = scheduler.schedule_at(recipe_id=5, run_at=run_at)
    assert job_id in scheduler.jobs
    scheduler.cancel(job_id)
    assert job_id not in scheduler.jobs
    scheduler.schedule_at(recipe_id=9, run_at=run_at)
    scheduler2 = Scheduler(storage_path=storage)
    assert scheduler2.jobs
