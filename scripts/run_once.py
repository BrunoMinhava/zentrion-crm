"""
================================================================================
MODULE: run_once
================================================================================
Responsibility:
    Standalone one-shot CLI entry point for the email->CRM sync engine: runs
    bot.worker.run_once() exactly once and prints the result. Handy for
    manual/ad-hoc runs (e.g. `python -m scripts.run_once`) outside of both
    the FastAPI app and the scripts.run_bot polling loop.

Data flow:
    scripts.run_once (CLI) -> bot.worker.run_once() (see bot/worker.py for
    the full pipeline) -> result dict printed to stdout.

Depends on:
    - bot.worker (run_once)

Exposes:
    (script only; no importable API beyond the run_once re-export)

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from bot.worker import run_once

if __name__ == "__main__":
    print(run_once())
