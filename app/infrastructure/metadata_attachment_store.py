"""Cross-platform private local storage for metadata record attachments.

Validates MIME magic bytes (with Pillow formats allowlist to block TIFF),
enforces bounded file & root quotas, stores blobs by random hex key outside
any public web/media root, and verifies SHA-256 integrity on every read.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import re
import threading
from uuid import uuid4

from PIL import Image

from app.domain.errors import InvalidInput, Unavailable
from app.domain.metadata_extensions import ALLOWED_ATTACHMENT_TYPES, MAX_ATTACHMENT_BYTES

STORAGE_KEY_RE = re.compile(r'^[a-f0-9]{32}\.blob$')
MAX_ROOT_BYTES = 512 * 1024 * 1024  # 512 MiB local root cap
MAX_ROOT_FILES = 10000
_LOCK = threading.Lock()


def validate_attachment_bytes(data: bytes, content_type: str) -> str:
    """Verify payload size, magic header, and decode safety; return SHA-256 hex."""
    ctype = (content_type or '').strip().lower()
    if ctype not in ALLOWED_ATTACHMENT_TYPES:
        raise InvalidInput('METADATA_ATTACHMENT_TYPE_INVALID')
    if not isinstance(data, (bytes, bytearray)) or not (0 < len(data) <= MAX_ATTACHMENT_BYTES):
        raise InvalidInput('METADATA_ATTACHMENT_SIZE_INVALID')
    raw = bytes(data)
    try:
        if ctype in ('text/plain', 'text/csv'):
            decoded = raw.decode('utf-8')
            if any(ord(c) < 32 and c not in '\n\r\t' for c in decoded):
                raise ValueError('control_char')
        elif ctype == 'application/pdf':
            if not raw.startswith(b'%PDF-'):
                raise ValueError('pdf_magic')
        elif ctype == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':
            if not raw.startswith(b'PK\x03\x04'):
                raise ValueError('xlsx_magic')
        elif ctype in ('image/png', 'image/jpeg'):
            sig = b'\x89PNG\r\n\x1a\n' if ctype == 'image/png' else b'\xff\xd8\xff'
            if not raw.startswith(sig):
                raise ValueError('image_magic')
            with Image.open(io.BytesIO(raw), formats=('PNG', 'JPEG')) as img:
                expected = 'PNG' if ctype == 'image/png' else 'JPEG'
                if img.format != expected or img.width * img.height > 16_000_000:
                    raise ValueError('image_dimensions')
                img.verify()
    except (ValueError, OSError, KeyError, Image.DecompressionBombError) as exc:
        raise InvalidInput('METADATA_ATTACHMENT_PAYLOAD_INVALID') from exc
    return hashlib.sha256(raw).hexdigest()


class MetadataAttachmentStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, storage_key: str) -> Path:
        if not isinstance(storage_key, str) or not STORAGE_KEY_RE.fullmatch(storage_key):
            raise Unavailable('METADATA_ATTACHMENT_UNAVAILABLE')
        target = (self.root / storage_key).resolve()
        if target.parent != self.root:
            raise Unavailable('METADATA_ATTACHMENT_UNAVAILABLE')
        return target

    def write(self, data: bytes) -> str:
        raw = bytes(data)
        with _LOCK:
            existing = [p for p in self.root.iterdir() if p.is_file() and STORAGE_KEY_RE.fullmatch(p.name)]
            if len(existing) >= MAX_ROOT_FILES:
                raise Unavailable('METADATA_ATTACHMENT_QUOTA')
            used = sum(p.stat().st_size for p in existing)
            if used + len(raw) > MAX_ROOT_BYTES:
                raise Unavailable('METADATA_ATTACHMENT_QUOTA')
            key = uuid4().hex + '.blob'
            target = self._safe_path(key)
            target.write_bytes(raw)
            return key

    def read(self, storage_key: str, expected_size: int, expected_sha256: str) -> bytes:
        try:
            target = self._safe_path(storage_key)
            data = target.read_bytes()
            if len(data) != expected_size or hashlib.sha256(data).hexdigest() != expected_sha256:
                raise ValueError('integrity_mismatch')
            return data
        except (OSError, ValueError) as exc:
            raise Unavailable('METADATA_ATTACHMENT_UNAVAILABLE') from exc

    def delete(self, storage_key: str) -> None:
        try:
            target = self._safe_path(storage_key)
            if target.is_file():
                target.unlink()
        except OSError:
            pass
