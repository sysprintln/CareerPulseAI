"""Application-wide logging configuration."""

import logging
import logging.config
import os
import warnings


DEFAULT_LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def configure_logging() -> None:
    """Configure consistent console logging once for API, workers, and scripts."""
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    logging.basicConfig(
        level=level,
        format=os.getenv("LOG_FORMAT", DEFAULT_LOG_FORMAT),
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        force=True,
    )
    logging.captureWarnings(True)
    logging.getLogger("httpx").setLevel(logging.INFO)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if level > logging.DEBUG:
        logging.getLogger("uvicorn.access").setLevel(logging.INFO)


def configure_library_warning_filters() -> None:
    """Handle known non-fatal dependency warnings without hiding new warnings."""
    warnings.filterwarnings(
        "ignore",
        message=r"All support for the `google\.generativeai` package has ended.*",
        category=FutureWarning,
        module=r"langchain_google_genai.*",
    )
