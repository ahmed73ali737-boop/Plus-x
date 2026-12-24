"""Bounded one-level archive inspection. No extraction, paths or identifiers in output."""
import hashlib
import stat
import struct
import zipfile
import zlib
from collections import Counter
from tools.restore_database import DatabaseReview, MAX_IMAGE, SQLITE


# Cumulative budgets per review. The individual ZIP cap also bounds central directory parsing.
MAXIMUM = {'archives': 512, 'members': 10_000, 'packed_bytes': 256 << 20,
           'expanded_bytes': 512 << 20, 'archive_bytes': 8 << 20}
CHUNK = 64 << 10
ARCHIVE_SUFFIXES = ('.zip', '.gz', '.gzip', '.tgz', '.tar', '.7z', '.rar', '.bz2', '.xz', '.zst')
DB_SUFFIXES = ('.db', '.sqlite', '.sqlite3', '.dump')
DB_SIDECARS = ('-wal', '-shm', '-journal')


def _sidecar(name, prefix):
    # WAL magic is retained when renamed. Sidecars cannot be validated
    # independently of their original database image.
    return (name.lower().endswith(DB_SIDECARS)
            or bytes(prefix[:4]) in (b'7\x7f\x06\x82', b'7\x7f\x06\x83')
            or prefix.startswith(b'\xd9\xd5\x05\xf9 \xa1c\xd7'))


def _kind(prefix):
    if prefix.startswith(b'\x1f\x8b'):
        return 'gzip'
    if prefix[:4] in (b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08'):
        return 'zip'
    if prefix.startswith((b'7z\xbc\xaf\x27\x1c', b'Rar!\x1a\x07', b'BZh', b'\xfd7zXZ\0',
                          b'\x28\xb5\x2f\xfd')) or prefix[257:262] == b'ustar':
        return 'opaque'
    return None


class Pending(Exception):
    """Reason codes never include member names or archive content."""


class ArchiveReview:
    def __init__(self, excluded, limits):
        if limits is None:
            limits = {}
        if not isinstance(limits, dict) or any(
                key not in MAXIMUM or type(value) is not int or not 1 <= value <= MAXIMUM[key]
                for key, value in limits.items()):
            raise ValueError('invalid archive limits')
        self.limits = {**MAXIMUM, **limits}
        self.excluded = excluded
        self.databases = DatabaseReview(excluded)
        self.reasons = Counter()
        self.used = Counter()
        self.detected = self.checked = self.matches = 0

    def report(self):
        return dict(detected=self.detected, checked_members=self.checked,
                    reappeared_members=self.matches, expanded_bytes=self.used['expanded_bytes'],
                    limits=self.limits, unresolved=dict(self.reasons))

    def _charge(self, key, value=1):
        if self.used[key] + value > self.limits[key]:
            raise Pending(key + '_limit')
        self.used[key] += value

    def inspect(self, stream, size, suffix):
        stream.seek(0)
        prefix = stream.read(512)
        if prefix.startswith((SQLITE, b'PGDMP')):
            stream.seek(0)
            self.databases.inspect(stream.read(size) if size <= MAX_IMAGE else prefix, size)
            return
        if _sidecar(suffix, prefix):
            self.databases.reasons['sqlite_sidecar_or_format'] += 1
        elif suffix.lower().endswith(DB_SUFFIXES):
            self.databases.reasons['unrecognized_database'] += 1
        kind = _kind(prefix)
        if not kind and not suffix.lower().endswith(ARCHIVE_SUFFIXES):
            return
        self.detected += 1
        try:
            if kind not in ('gzip', 'zip'):
                raise Pending('unrecognized_archive')
            if size > self.limits['archive_bytes']:
                raise Pending('archive_bytes_limit')
            self._charge('archives')
            self._charge('packed_bytes', size)
            stream.seek(0)
            if kind == 'zip':
                self._zip(stream)
            else:
                self._gzip(stream, size)
        except Pending as exc:
            self.reasons[exc.args[0]] += 1
        except (EOFError, ValueError, OSError, RuntimeError, OverflowError,
                zipfile.BadZipFile, zlib.error, struct.error):
            self.reasons['unreadable_archive'] += 1

    def _member(self, blocks, name=''):
        digest = hashlib.sha256()
        prefix = bytearray()
        image = bytearray()
        length = 0
        for block in blocks:
            self._charge('expanded_bytes', len(block))
            digest.update(block)
            if len(prefix) < len(SQLITE) or prefix.startswith(SQLITE):
                if length + len(block) <= MAX_IMAGE:
                    image.extend(block)
            length += len(block)
            if len(prefix) < 512:
                prefix.extend(block[:512-len(prefix)])
        if prefix.startswith((SQLITE, b'PGDMP')):
            self.databases.inspect(image if length <= MAX_IMAGE else prefix, length)
        elif _sidecar(name, prefix):
            self.databases.reasons['sqlite_sidecar_or_format'] += 1
        elif name.lower().endswith(DB_SUFFIXES):
            self.databases.reasons['unrecognized_database'] += 1
        if _kind(prefix) or name.lower().endswith(ARCHIVE_SUFFIXES):
            self.reasons['nested_archive'] += 1
        self.checked += 1
        self.matches += int(digest.hexdigest() in self.excluded)
        return length

    def _zip(self, stream):
        with zipfile.ZipFile(stream) as archive:
            for member in archive.infolist():
                self._charge('members')
                if member.flag_bits & 1:
                    self.reasons['encrypted'] += 1
                    continue
                if member.is_dir() and member.file_size == 0:
                    continue
                if (member.is_dir() or stat.S_ISLNK(member.external_attr >> 16)
                        or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    self.reasons['unsupported_member'] += 1
                    continue
                if member.file_size > self.limits['expanded_bytes'] - self.used['expanded_bytes']:
                    raise Pending('expanded_bytes_limit')
                with archive.open(member) as source:
                    length = self._member(iter(lambda: source.read(CHUNK), b''), member.filename)
                    if length != member.file_size:
                        raise Pending('invalid_member_size')

    def _gzip(self, stream, size):
        # One digest per concatenated gzip member. Refuse trailing non-member data.
        remaining = size

        def read_chunk():
            nonlocal remaining
            block = stream.read(min(CHUNK, remaining))
            remaining -= len(block)
            return block

        data = read_chunk()
        while data:
            self._charge('members')
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)

            def blocks(current_decoder=decoder):
                nonlocal data
                while not current_decoder.eof:
                    if not data:
                        raise Pending('truncated_gzip')
                    yield current_decoder.decompress(data, CHUNK)
                    if not current_decoder.eof:
                        data = current_decoder.unconsumed_tail or read_chunk()
            self._member(blocks())
            data = decoder.unused_data or read_chunk()
        if remaining:
            raise Pending('changed_archive')
