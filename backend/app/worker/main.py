import asyncio
import logging
import signal

from app.core.config import get_settings
from app.core.db import init_db
from app.services.queue import VISIBILITY_TIMEOUT, get_sqs_client
from app.worker import registry  # noqa: F401  (registers the job handlers)
from app.worker.processor import process_message

log = logging.getLogger("worker")


async def run() -> None:
    settings = get_settings()
    sqs = get_sqs_client()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        # Let the job in progress finish before exiting, so deploys don't lose work.
        loop.add_signal_handler(sig, stop.set)

    client = await init_db()
    log.info("Worker started, polling %s", settings.sqs_queue_url)
    try:
        while not stop.is_set():
            resp = await asyncio.to_thread(
                sqs.receive_message,
                QueueUrl=settings.sqs_queue_url,
                MaxNumberOfMessages=5,
                WaitTimeSeconds=20,
                VisibilityTimeout=VISIBILITY_TIMEOUT,
            )
            for message in resp.get("Messages", []):
                await process_message(sqs, settings.sqs_queue_url, message)
    finally:
        await client.close()
        log.info("Worker stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(run())
