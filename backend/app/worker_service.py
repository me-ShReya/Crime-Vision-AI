"""Standalone worker process entrypoint for distributed Compose deployments.

The API replicas never run inference inline; they write durable job rows and
publish Redis Stream notifications. This process does the model work.
"""

from __future__ import annotations

import logging
import signal
import threading
import time

from . import worker
from .config import settings
from .db import init_db

log = logging.getLogger("crimevision.worker_service")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    init_db()
    recovered = worker.sweep_interrupted()
    if recovered:
        log.warning("requeued %s interrupted job(s)", recovered)
    worker.start()
    log.info(
        "worker service online (id=%s, threads=%s, broker=%s)",
        settings.worker_id,
        settings.worker_threads,
        worker.broker_label(),
    )

    stop = threading.Event()

    def _shutdown(_signum, _frame) -> None:  # noqa: ANN001
        stop.set()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    try:
        while not stop.wait(1.0):
            pass
    finally:
        worker.stop()
        log.info("worker service stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
