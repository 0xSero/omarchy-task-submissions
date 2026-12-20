"""Process logging configuration for the library server."""
import logging
import os
import sys

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging(environ=None, stream=None):
    env = os.environ if environ is None else environ
    level_name = str(env.get("LOG_LEVEL", "INFO")).upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=level, format=LOG_FORMAT, stream=stream or sys.stderr)
    return root
