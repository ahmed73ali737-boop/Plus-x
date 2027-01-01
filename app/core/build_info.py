"""Central build metadata for Eventna إيفنتنا.

VERSION is the source release number. Environment overrides are reserved for
packaged deployments and CI build labels.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _source_version() -> str:
    try:
        value = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        return value or "0.0.0-dev"
    except OSError:
        return "0.0.0-dev"


APP_NAME = "Eventna إيفنتنا"
APP_VERSION = os.environ.get("PULSEX_APP_VERSION") or _source_version()
BUILD_LABEL = os.environ.get("PULSEX_BUILD_LABEL") or f"source-v{APP_VERSION}"
API_VERSION = os.environ.get("PULSEX_API_VERSION", "1")


def check_image_revision(marker: Path, label: str) -> None:
    # Source checkouts have no baked marker. Container runtime overrides must
    # agree with the value used to generate the OCI revision label.
    if not marker.exists():
        return
    revision = marker.read_text(encoding='ascii').strip()
    if label != 'git-' + revision:
        raise RuntimeError('IMAGE_BUILD_LABEL_MISMATCH')
    if os.environ.get('PULSEX_ENV') == 'production' and not re.fullmatch('[0-9a-f]{40}', revision):
        raise RuntimeError('FULL_IMAGE_REVISION_REQUIRED')


check_image_revision(Path('/usr/local/share/eventna-image-revision'), BUILD_LABEL)


def runtime_identity() -> dict[str, str]:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "build": BUILD_LABEL,
        "api_version": API_VERSION,
    }
