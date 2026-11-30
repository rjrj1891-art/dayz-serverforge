# Loaded automatically by Gunicorn from the repository root.
import os
import subprocess
import sys
from pathlib import Path


def post_worker_init(worker):
    if not os.getenv("DISCORD_BOT_TOKEN"):
        return
    try:
        worker.ticket_process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve().with_name("ticket_bot.py"))],
            close_fds=True,
        )
        worker.log.info("Ticket bot subprocess started")
    except OSError:
        worker.log.exception("Ticket bot startup failed; HTTP remains available")


def worker_exit(server, worker):
    proc = getattr(worker, "ticket_process", None)
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
