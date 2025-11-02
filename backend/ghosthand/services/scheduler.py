"""Persistent scheduler capable of Windows Task Scheduler export."""
from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..config import CACHE_DIR

try:  # pragma: no cover - optional dependency
    import win32com.client  # type: ignore
except Exception:  # pragma: no cover - allow non-Windows testing
    win32com = None


@dataclass
class ScheduledJob:
    id: str
    recipe_id: int
    run_at: datetime
    mode: str = "assist"

    def to_dict(self) -> Dict[str, object]:
        data = asdict(self)
        data["run_at"] = self.run_at.astimezone(timezone.utc).isoformat()
        return data

    @staticmethod
    def from_dict(payload: Dict[str, object]) -> "ScheduledJob":
        return ScheduledJob(
            id=str(payload["id"]),
            recipe_id=int(payload["recipe_id"]),
            run_at=datetime.fromisoformat(str(payload["run_at"])).astimezone(timezone.utc),
            mode=str(payload.get("mode", "assist")),
        )


class Scheduler:
    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path = storage_path or (CACHE_DIR / "scheduler.json")
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self.jobs: Dict[str, ScheduledJob] = {}
        self._lock = threading.Lock()
        self._loop_thread: Optional[threading.Thread] = None
        self._loop_stop = threading.Event()
        self._load()

    def _load(self) -> None:
        if not self.storage_path.exists():
            return
        data = json.loads(self.storage_path.read_text("utf-8"))
        for item in data.get("jobs", []):
            job = ScheduledJob.from_dict(item)
            self.jobs[job.id] = job

    def _save(self) -> None:
        payload = {"jobs": [job.to_dict() for job in self.jobs.values()]}
        self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def schedule(self, job: ScheduledJob) -> str:
        with self._lock:
            if not job.id:
                job.id = uuid.uuid4().hex
            self.jobs[job.id] = job
            self._save()
        return job.id

    def schedule_at(self, *, recipe_id: int, run_at: datetime, mode: str = "assist") -> str:
        job = ScheduledJob(id=uuid.uuid4().hex, recipe_id=recipe_id, run_at=run_at, mode=mode)
        return self.schedule(job)

    def due_jobs(self, now: Optional[datetime] = None) -> List[ScheduledJob]:
        now = (now or datetime.utcnow()).replace(tzinfo=timezone.utc)
        with self._lock:
            return [job for job in self.jobs.values() if job.run_at <= now]

    def cancel(self, job_id: str) -> None:
        with self._lock:
            if job_id in self.jobs:
                del self.jobs[job_id]
                self._save()

    def export_windows_task_xml(self, job: ScheduledJob) -> str:
        trigger_time = job.run_at.strftime("%Y-%m-%dT%H:%M:%S")
        return f"""
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <TimeTrigger>
      <StartBoundary>{trigger_time}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>ghosthand.exe</Command>
      <Arguments>run --recipe {job.recipe_id} --mode {job.mode}</Arguments>
    </Exec>
  </Actions>
</Task>
""".strip()

    def register_with_windows(self, job: ScheduledJob) -> None:  # pragma: no cover - Windows only
        if win32com is None:
            raise RuntimeError("pywin32 is required to register scheduled tasks")
        scheduler = win32com.client.Dispatch("Schedule.Service")
        scheduler.Connect()
        root_folder = scheduler.GetFolder("\\")
        definition = scheduler.NewTask(0)
        definition.RegistrationInfo.Description = f"GhostHand job {job.id}"
        trigger = definition.Triggers.Create(1)  # time trigger
        trigger.StartBoundary = job.run_at.strftime("%Y-%m-%dT%H:%M:%S")
        trigger.Enabled = True
        action = definition.Actions.Create(0)
        action.Path = "ghosthand.exe"
        action.Arguments = f"run --recipe {job.recipe_id} --mode {job.mode}"
        root_folder.RegisterTaskDefinition(
            f"GhostHand_{job.id}",
            definition,
            6,
            "",
            "",
            3,
        )

    def start_background(self, callback: Callable[[ScheduledJob], None], poll_interval: float = 1.0) -> None:
        if self._loop_thread and self._loop_thread.is_alive():
            return

        def runner() -> None:
            while not self._loop_stop.is_set():
                now = datetime.utcnow().replace(tzinfo=timezone.utc)
                for job in self.due_jobs(now):
                    callback(job)
                    self.cancel(job.id)
                self._loop_stop.wait(poll_interval)

        self._loop_stop.clear()
        self._loop_thread = threading.Thread(target=runner, daemon=True)
        self._loop_thread.start()

    def stop_background(self) -> None:
        if self._loop_thread and self._loop_thread.is_alive():
            self._loop_stop.set()
            self._loop_thread.join(timeout=2.0)
            self._loop_thread = None


__all__ = ["ScheduledJob", "Scheduler"]
