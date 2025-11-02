"""Entry point for packaged GhostHand engine."""
from __future__ import annotations

import uvicorn


def main() -> None:
    uvicorn.run(
        "ghosthand.main:app",
        host="127.0.0.1",
        port=8787,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()

