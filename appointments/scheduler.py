import logging
import os
import sys
import threading
import time

from django.db import close_old_connections

logger = logging.getLogger(__name__)
_started = False


def _scheduler_loop():
    from .export_service import is_auto_export_due, run_export
    from .models import ExportLog, ExportSettings

    # Small initial delay so migrations/startup finish cleanly
    time.sleep(5)
    while True:
        try:
            close_old_connections()
            cfg = ExportSettings.get_solo()
            if is_auto_export_due(cfg):
                log, _, fname = run_export(trigger=ExportLog.Trigger.AUTO, user=None)
                logger.info("Auto export completed: %s (ok=%s)", fname, log.success)
        except Exception:
            logger.exception("Auto export scheduler check failed.")
        time.sleep(30)


def start_scheduler_if_applicable():
    """Start the lightweight background export scheduler only under runserver."""
    global _started
    if _started:
        return
    if "runserver" not in sys.argv:
        return
    # Avoid running twice under Django's StatReloader parent process
    if os.environ.get("RUN_MAIN") != "true" and "--noreload" not in sys.argv:
        return
    _started = True
    thread = threading.Thread(target=_scheduler_loop, name="clinic-auto-export", daemon=True)
    thread.start()
