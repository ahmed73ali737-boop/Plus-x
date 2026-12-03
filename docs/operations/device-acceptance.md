# Device operational acceptance

The Devices screen adds **جاهزية التشغيل ومحضر الاختبارات**. A current site
manager with active tenant membership is required. Platform authority alone does
not confer tenant access. Device credentials authorize heartbeat/gate operations,
never this acceptance editor. Acceptance is evidence, not admission authority.

## Local verification

Run in an isolated checkout with the test dependencies installed:

```sh
PYTHONPATH=.:tests python -m pytest tests/test_device_acceptance.py tests/test_device_acceptance_http.py tests/test_device_admission_scope.py tests/test_public_device_tenant_scope.py tests/test_architecture.py -q
node --check web/device-operations.mjs
```

`test_device_acceptance_http.py` uses real sessions, CSRF and ownership cutover.
Set `PX_TENANT_TEST_DATABASE_URL` to an explicitly disposable local PostgreSQL
connection to run its native variant; the fixture creates and drops its own schema.
Do not point it at a production database. SQLite success is not PostgreSQL,
browser, physical-device or production acceptance.

## Operator procedure from screens

1. Open the intended event/agency administration page, then Devices. Confirm the
   site and device identity, type, allowed checkpoint codes and shift window.
   Enroll a test device if necessary; securely copy its one-time token and link
   the intended browser. A display/tablet token does not grant operator gate scope.
2. Select the device in the operational panel. Refresh after a heartbeat. The
   panel checks active status, valid tenant binding, active shift, heartbeat age
   (at most 300 seconds), synchronization age (at most 900 seconds), and zero
   pending operations. Future/invalid timestamps fail freshness checks. A denied
   tenant or mismatched binding blocks the report, rather than showing a false
   readiness pass. Telemetry is device-reported; the server validates timestamps
   it records but does not independently prove physical success.
3. On the actual device, open the scanner, grant camera permission and scan an
   authorized local test guest at the intended checkpoint. Record observed
   behavior, device/browser version, time and relevant test receipt identifier.
   Test a disallowed checkpoint/expired shift to verify admission still rejects.
   Never put bearer tokens, guest private data or passwords into notes.
4. If printing is part of this device's workflow, print a local test document and
   inspect physical output, orientation, legibility and duplication. Otherwise
   choose **لا ينطبق** and explain why. A successful browser print dialog is not
   evidence that paper was printed. Nothing in this panel commands a printer.
5. Prepare the authorized offline guest snapshot while online. Disconnect the
   test device's network, perform an allowed local test scan, inspect the pending
   queue, reconnect, synchronize, and inspect the server receipt and queue count.
   Verify the receipt is not duplicated. Record observed timings and result.
   An offline device cannot learn a server-side revocation until reconnect; never
   interpret the offline cache as proof of live server authority.
6. Enter each result: not tested, operator-reported pass, operator-reported fail,
   or not applicable with reason. Notes are mandatory for every completed result.
   Save the report. The server records actor, timestamp, generation and
   configuration fingerprint. “Recorded” means a report exists, not that all
   hardware passed. The server never manufactures camera/printer/offline passes.
7. Change a device policy or disable/re-enable it and refresh. The previous report
   becomes **قديم**. The old notes remain visible in the persisted evidence but
   the form starts untested. Run the relevant physical tests again. Explicit
   reset removes the current report; prior secret-free operation receipts remain.
8. To rotate credentials, press **تدوير رمز الطرفية**, review the confirmation,
   securely save the token displayed once, then re-link the physical device.
   The old token immediately fails subsequent server authorization. Heartbeat
   and sync timestamps reset, requiring fresh telemetry under the new token;
   pending queue count is preserved. Acceptance becomes stale. Click hide/refresh
   to remove the token from the screen. Never paste it into evidence notes.
9. If a rotation response is lost, retry the same operation: it returns a
   secret-free receipt and does not rotate twice. The original secret cannot be
   recovered. Refresh diagnostics and deliberately rotate again with a new
   request key, then re-link. Reusing a key with changed intent is rejected.
   Stale revision/fingerprint requests return conflict: refresh before a new edit.

## Integration contract

- Install `install_device_acceptance_routes(app, engine, identify)` before static
  fallback routes, using the normal management-aware session identifier.
- Render `renderDeviceOperations({host,current})` from `web/device-operations.mjs`
  inside the existing Devices tab; include that module in service-worker assets.
- `SqlDeviceRepository` inherits `SqlDeviceAcceptance`; no new persistence adapter
  installation is required. Add `DeviceAcceptanceRepository` methods to the
  existing device port. Its mixin imports the new table definitions; central
  metadata exports may also import `device_acceptance_tables` explicitly.
- Migration 042 must create `px_device_acceptance` and
  `px_device_operation_requests` matching `device_acceptance_tables.py`. No
  plaintext tokens or encryption keys are stored. Existing devices lazily get
  acceptance state on the first mutation under the device lock.
- GET `.../devices/{did}/operations`; POST `.../devices/{did}/rotate-token`;
  PUT `.../devices/{did}/acceptance`. Responses use `Cache-Control: no-store`.
  Mutations require `expected_revision`, `expected_fingerprint`, `request_key`;
  acceptance requires exactly camera, printer, offline_recovery checks or
  `reset: true`. Every operation takes tenant authority before the device lock.
- Audit details contain only device ID and revision, never token or evidence text.
  Receipts bind key to actor, operation and exact payload hash. Report retries
  compute current state so a historic receipt cannot resurrect valid evidence.

No physical device, camera, printer or production credential was used during
implementation. Record those acceptance results only after an operator completes
the procedure on the deployment's actual equipment.
