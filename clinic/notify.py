"""Messages to staff. With no webhook set, they go to the terminal."""

import json
import logging
import threading
import urllib.request

from . import config

logger = logging.getLogger("clinic-notify")


def send(text: str) -> bool:
    if not config.STAFF_WEBHOOK_URL:
        logger.warning("STAFF: %s", text)
        return True
    request = urllib.request.Request(
        config.STAFF_WEBHOOK_URL, json.dumps({"text": text}).encode(), {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            return True
    except (OSError, ValueError):
        # The request is still in the book, and `staff watch` will reach the backup person.
        logger.exception("could not notify staff")
        return False


def send_in_background(text: str) -> None:
    """For live calls, where waiting for a web request would silence the agent."""
    threading.Thread(target=send, args=(text,), daemon=True).start()
