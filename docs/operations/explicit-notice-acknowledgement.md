# Explicit registration and attendance notice acknowledgement

The new guest, public registration, RSVP and on-site reception forms show a
separate, initially unchecked acknowledgement of the displayed published privacy
and terms text. The original phone/attendance-processing consent remains separate.
The request uses `notice_consent: true` only after the extra acknowledgement.

The server binds the receipt to that event's immutable published version, stores a
SHA-256 digest of the exact notice texts, site and version, its publication time,
and the server receipt time. The receipt is part of the same audit transaction as
the actual guest registration or invitation action. No free-form request claims
can select the receipt's assurance or its attesting actor.

Self-service forms are labelled `self_declared`, without verified identity.
On-site reception records the authenticated staff member's `operator_attested`
statement. It does not pretend to be an independently observed visitor signature.
An RSVP decline remains possible without consent. Opening an existing guest pass
does not mint a new receipt.

Compatibility is explicit: older clients that send only `consent` and
`notice_version` keep their original version reference. Historic phone consent is
not reinterpreted as a terms acknowledgement. Registration received after an
offline period still refers to the presented published version, even if a later
version exists. It is not labelled consent to the latest notice. The separate
survey/poll/feedback collection policy uses its own current-policy re-consent
contract and outbox review flow.

The source includes prepared acceptance cases in
`tests/test_explicit_notice_acknowledgement.py`; no execution is asserted by this
document. This is an evidence mechanism, not an assertion that policy text or a
particular consent satisfies a jurisdiction's legal requirements.
