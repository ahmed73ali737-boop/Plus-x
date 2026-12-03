# Private chat files and search

Composition: import `tenant_chat_file_tables` alongside chat tables; install
`SqlTenantChatFiles` as `persistence.tenant_chat_files`, and annotate it with
`TenantChatFileRepository`. Register `install_tenant_chat_file_routes(app, engine,
identify, lambda: PrivateChatArtifacts(chat_root), validate_payload)` before the static fallback.
Register migration `041_tenant_chat_files.sql`. Configure a dedicated private
`PX_CHAT_FILES_DIR` outside web/public media, separate from audit exports. The root
should use a persistent local volume owned by the application account, mode 0700.
Provision it on each deployment consistently; multiple instances must share the
same POSIX volume and locking semantics. Back up the database and files together.
Windows is explicitly unavailable (`CHAT_FILES_POSIX_REQUIRED`); no insecure
fallback or public-media path is used.

Uploads attach only to an existing message written by the current participant.
The tenant authority lock serializes upload finalization against participant
removal and tenant lifecycle changes. Both the initial request and finalization
check live membership; downloads, listings and search also require an active
tenant and matching current room membership. Owner status alone does not permit
reading a room. Plain text is rendered as text, never inserted as HTML.

The binary upload body is bounded while reading, including chunked bodies. Files
are limited to 2 MiB, UTF-8 TXT, verified PNG or JPEG (JPG extension); images are
limited to 16 million pixels. Five files/message, 1000 files/tenant and 100 MiB/tenant
are enforced under the authority lock. The private directory is capped at 10000
entries and 1 GiB, with 256 MiB filesystem headroom, serialized by POSIX flock.

Request keys deduplicate identical uploads, reject changed content/name/type, and
do not create a second file on replay. If the database fails after a file is
written, the orphan is retained privately and counts against directory capacity.
There is deliberately no automatic cleanup, overwrite, public listing, deletion
endpoint, or unsafe filename-to-path conversion. A storage cap stops new writes
with unavailable; it does not delete history. For reclaiming orphan space,
operators must stop writers, back up both stores, reconcile storage keys against
committed metadata, and review a separate maintenance operation. Retention and
backup policy remain operator responsibilities.

Downloads read at most 2 MiB under the tenant lock using pinned descriptors with
no symlink following, regular-file/link-count/size checks and SHA256 verification.
They return octet-stream with attachment disposition, no-store, nosniff and a
sandbox CSP; no inline viewer, range stream or public link is provided. Revocation
prevents subsequent access; already delivered bytes cannot be recalled.

Room search is literal (LIKE metacharacters escaped), parameterized, limited to
200 characters and 100 results/page, with an increasing sequence cursor. File lists
use a bounded ID cursor. Polling remains the chat transport. The screen clears
messages, files and search results on room switch/revocation and fences late
responses by room generation. File input is attached to the sender's own message.
