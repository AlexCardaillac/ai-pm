"""AI PM PWA backend."""

import os

DEV_VERSION = "0.1.0"


def _version() -> str:
    """The release this image was built from (APP_VERSION, set from the git tag by CI),
    without a leading "v"; DEV_VERSION outside a release image."""
    return os.environ.get("APP_VERSION", "").strip().removeprefix("v") or DEV_VERSION


__version__ = _version()
