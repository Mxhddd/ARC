"""PyInstaller build helper for the GhostHand engine."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist"


def ensure_pyinstaller() -> None:
    try:
        import pyinstaller  # type: ignore  # noqa: F401
    except Exception as exc:  # pragma: no cover - runtime guard
        raise SystemExit(
            "PyInstaller is required. Install it with `python -m pip install pyinstaller` before running this script."
        ) from exc


def run() -> None:
    ensure_pyinstaller()
    DIST_DIR.mkdir(exist_ok=True)
    build_dir = DIST_DIR / "ghosthand-engine"
    if build_dir.exists():
        shutil.rmtree(build_dir)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name=ghosthand-engine",
        "--collect-data=ghosthand",
        "--hidden-import=uvicorn",
        "--hidden-import=pydantic",  # ensure runtime validators are present
        str(PROJECT_ROOT / "backend" / "ghosthand" / "__main__.py"),
    ]
    print("Executing", " ".join(cmd))
    subprocess.check_call(cmd, cwd=PROJECT_ROOT)

    # Stage docs and sample specification for the packaged build.
    output_dir = PROJECT_ROOT / "dist" / "ghosthand-engine"
    docs_src = PROJECT_ROOT / "docs"
    if docs_src.exists():
        shutil.copytree(docs_src, output_dir / "docs", dirs_exist_ok=True)

    archive_path = DIST_DIR / "ghosthand-engine.zip"
    if archive_path.exists():
        archive_path.unlink()
    shutil.make_archive(archive_path.with_suffix(""), "zip", output_dir)
    print(f"Build complete -> {archive_path}")


if __name__ == "__main__":
    run()

