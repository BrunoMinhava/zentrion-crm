"""
================================================================================
MODULE: run_bot
================================================================================
Responsibility:
    Standalone polling entry point for the email->CRM sync engine: calls
    bot.worker.run_once() in a loop, sleeping POLL_SECONDS between runs, so
    you can run the bot as a long-lived process outside of the FastAPI app.

Data flow:
    scripts.run_bot.main() -> bot.worker.run_once() (see bot/worker.py for
    the full pipeline), on a fixed interval, forever, logging each cycle's
    result or error.

Depends on:
    - app.config (POLL_SECONDS)
    - bot.worker (run_once)

Exposes:
    main()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
import time

from app.config import POLL_SECONDS
from bot.worker import run_once

logger = logging.getLogger(__name__)


def main() -> None:
    """Run bot.worker.run_once() in an infinite polling loop, sleeping POLL_SECONDS between runs.

    Meant to be run as a standalone process (`python -m scripts.run_bot`),
    separate from the FastAPI app — e.g. under a process supervisor. Any
    exception from run_once() gets caught and logged so a single bad cycle
    (say, a transient IMAP outage) doesn't take down the whole polling loop.

    Returns:
        Never returns during normal operation — it's an infinite loop.
    """
    logger.info("BOT INICIADO")
    while True:
        try:
            result = run_once()
            logger.info("SYNC: %s", result)
        except Exception as e:
            logger.error("ERRO BOT: %s", e, exc_info=True)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
