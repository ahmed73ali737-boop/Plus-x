# Local site campaigns

Implementation candidate: 14 December 2026. **Source authored; execution and acceptance deferred by the owner until all implementation work is finished.**

## Scope

This is Plus-x's local editorial workflow for an existing site `ad` record. It uses the site's ad shapes, placements, content-addressed media uploads, published versions, tenant ownership, staff authorization and local `ad_view`/`ad_click` facts. It does not create a paid advertising account, spend budget, payment, auction, cross-site audience, remote delivery or Engagement integration.

A campaign belongs to one explicitly tenant-owned event or agency page and one existing ad code. The mapping is permanent, including after archive. An unbound published ad continues to use its historical rendering and collection rules. Once bound, the code cannot fall back to the site's mutable record while the campaign is inactive; changing the record's kind, title or code placement does not remove the binding. A new campaign after archive needs a new ad code.

The Studio panel is `renderCampaigns` from `web/admin-campaigns.mjs`, with its stylesheet loaded by the module. Its integration accepts `host`, `current`, `user`, `isActive` and an optional `onOpenAds` navigation callback. It returns a disposer. The integration coordinator adds the Studio navigation entry, overview link, cleanup and static-cache assets.

## Editor and reviewer journey

1. Save an ad in the site's ordinary **الإعلانات والعروض** editor. Campaign creation chooses from the saved records, using the current site draft revision.
2. Create a campaign. Binding immediately suppresses that code in fresh public projections until it is independently approved and scheduled. Existing unbound ads remain unaffected.
3. Edit the campaign's own copy of the ad. The editor includes title, body, media, link, format, placement, order, start/end and the permitted sources: `web`, `qr`, `kiosk`. It does not overwrite the site draft. There is no person list, email list, arbitrary targeting expression or secret targeting payload.
4. Supply both aware timestamps before submission. The start is inclusive, the end exclusive, and the window is at most 366 days. A campaign cannot be submitted, approved, scheduled or resumed after its end. A media-free ad is valid; media must use the existing `/media/<sha256>.(png|jpg|webp|mp4)` upload paths before submission. The application never fetches mutable remote assets to approve them.
5. Submit the saved draft. This inserts an immutable snapshot with the normalized creative, sources, site/code/tenant, submission-time template reference, site version and draft revision, submitter and authority reference. Later site draft edits or publications cannot change this snapshot.
6. Another authorized manager reviews the saved snapshot and approves or rejects with a bounded reason code. The creator and everyone who edited or submitted this draft are excluded from both review decisions. Tenant ownership alone never grants site editing or review authority.
7. Schedule the approved snapshot. The site's current published version must still contain an enabled `ad` with the bound code. Scheduling uses the approved window and sources. It cannot silently change them.
8. Pause/resume during the window, explicitly revoke approval, or end and archive. Opening a new draft withdraws current delivery and review. A new submission and independent approval are required before scheduling again.

An elapsed window changes the derived delivery status to `expired` without a background writer. An editor can end and archive that historical campaign. Approval withdrawal never deletes snapshots, receipts, the campaign or historical accepted measurements.

## State transitions

| Action | From | Result |
| --- | --- | --- |
| Create | Unbound saved site ad | `draft`, revision 1 |
| Save | `draft`, `rejected` | `draft`, next revision |
| Submit | `draft`, `rejected` | `submitted`, new immutable snapshot |
| Approve / reject | `submitted` | `approved` / `rejected`, independent actor |
| Schedule | `approved` | `scheduled`, only approved configuration |
| Pause / resume | `scheduled` / `paused` | `paused` / `scheduled` |
| Revise | `submitted`, `approved`, `scheduled`, `paused`, `revoked` | `draft`, delivery withdrawn |
| Revoke | `approved`, `scheduled`, `paused` | `revoked`, approval pointer withdrawn |
| End | `approved`, `scheduled`, `paused` | `ended` |
| Archive | `draft`, `rejected`, `revoked`, `ended` | `archived` |

`running`, `expired`, `authority_changed` and `not_published` are display states derived from current facts; they are not independent scheduling workers.

## Authority, concurrency and privacy

All management actions first apply the existing site actor rules and explicit current tenant membership. Mutations hold the same tenant ownership lock as removal, suspension and transfer, then the campaign row. Revisions use a compare-and-swap update. Commands carry a bounded request key; an identical retry returns its stored acknowledgement and current authorized detail without repeating the transition. Reusing the key with another action/body conflicts. Receipts are scoped to the tenant, site, actor and membership `joined_at` generation.

Approvals record the current tenant ownership and lifecycle revisions, membership generations for submitter and reviewer, and a fingerprint of their relevant site authorization facts. Public delivery requires current active principals, membership generations, unchanged ownership/lifecycle references and valid current site management authority matching those facts. Removing and rejoining a tenant, transferring ownership, or suspending/resuming a tenant does not restore an old approval. Coordinated migration 062 adds monotonic authority generations for user activation, site assignments, organization memberships/status and event participations. These generations advance atomically on actual authorization changes, so returning those rows to previous values cannot revive an old approval. Exact no-op saves do not advance a generation. Participation validity windows are now loaded in the authorization projection as well. Explicit campaign `revoke` is a durable withdrawal regardless of later actor reactivation.

Snapshots and approval rows have insert-only adapter methods. The public projection verifies the snapshot hash and approval's reference and returns only the approved creative and a bounded measurement marker. Draft content, staff identities, membership stamps and review internals never enter the anonymous response. Generic audit and command receipts contain only bounded IDs, actions, state/revision, reason codes and a snapshot hash. They omit creative text, URLs and bodies. The Studio history is paged.

Lists page up to 100 campaigns; a site has at most 200 retained campaign bindings and a draft has at most 32 contributing accounts. Campaign approval material stays scoped to the same page when its event config is embedded in an agency bundle.

## Public refresh and measurement

The public bundle accepts `source=web|qr|kiosk`. `GET /api/public/site/{slug}/ad-campaigns` rechecks the current page, parent, participation and tenant scope and returns the currently eligible approved ads plus unbound legacy ads. Source is a display choice reported by the client, not an identity or proof of a physical device.

`public-campaigns.mjs` refreshes while the page is visible every 15 seconds, hides known bound ads on an offline/error response, and expires a verified projection after at most 30 seconds measured against a monotonic client clock. Visibility changes recheck freshness. Campaign media and callbacks detached by refresh cannot contribute new measurements. Advertising areas are reconciled without replacing unrelated forms on the landing page. Embedded parent campaign ads are suppressed because that parent config is not an approved placement on the child page.

These are online freshness semantics, not an assertion of instantaneous removal from every device. A previously loaded legacy/offline bundle from before a code was bound cannot discover a new binding without reconnecting. Existing unbound offline behavior is intentionally retained; known campaign-bound material requires fresh verification. Retiring or clearing older kiosk caches at rollout, or changing all legacy offline advertising policy, remains an explicit operational decision. No client-side flow can revoke already saved screenshots or external browser caches.

The collection adapter must call `collection_payload(tx, site, seen_config, target, source, payload)` for both ad kinds. Bound submissions carry the served `campaign_id`, `approved_revision` and `snapshot_hash`; the server verifies them against a currently deliverable snapshot and stamps the tenant itself. Unsupported/stale/offline reports are rejected, never relabeled as another approved material. Legacy ad facts keep their historical unbound semantics. Campaign deduplication is per kind, campaign, approved snapshot and session; no visitor identifier is returned in the campaign report.

Measurement uses SQL aggregates over accepted existing submission facts and server attribution. Defaults cover the last 30 days by server receipt time, with a maximum 366-day filter; an approved snapshot revision can be selected. Totals and up to 100 source/revision breakdown rows are returned. Larger breakdowns are explicitly marked truncated while totals remain complete. The UI labels these as client-reported views/clicks, supplies no verified reach or unique people, and leaves click/view ratio unavailable when the denominator is zero. It does not attribute legacy facts retroactively or claim spend, conversion or revenue.

## Integration points

- Register `SqlAdCampaignRepository()` as `persistence.ad_campaigns` and type it with `AdCampaignRepository`.
- Import `ad_campaign_tables` into the common metadata bootstrap and register migration `ops/054_ad_campaigns.sql`.
- Call `install_ad_campaign_routes(app, engine, identify)` from the server composition root.
- Wire `renderCampaigns` into Studio with lifecycle disposal, navigation and the optional existing-ad-editor callback.
- Add `admin-campaigns.mjs`, `admin-campaigns.css` and `public-campaigns.mjs` to the coordinated static-cache change.
- In the collection service ad branch, call `collection_payload`; keep legacy dedup and use `f"{kind}:campaign:{clean['campaign_id']}:{clean['approved_revision']}:{body['session_id']}"` when the cleaned payload has a campaign reference.
- The public service includes the coordinator-requested `policy_projection` legal fields for the page, event and agency cards. Its import resolves when the coordinator's legal module is integrated.

The public bundle gains one campaign-binding read per event/agency page, plus one for an embedded event. Only a page with campaign bindings loads authority context: at most six set-based queries including the grouped generation lookup, independent of campaign count. There are no reads per child agency or per individual campaign. Existing public query-budget acceptance must be assessed against the final integrated source after the implementation freeze.

## Deferred acceptance and release

Prepared source cases: `tests/test_ad_campaigns.py`, `tests/test_campaign_authority_generations.py` and `tests/ad_campaign_public.mjs`. They cover independent approval, immutable content after a later publication, source/window enforcement, lifecycle, revocation/rejoin fences, scope, exact retries and revision conflicts, bounded targeting/media, attribution/redaction, monotonic freshness and bounded public authority queries.

**No pytest, Node, compilation, linting, migration execution, browser run, scanner, load test or other check was executed for this candidate.** After all implementation ends, the coordinator must run the relevant final-source cases, native PostgreSQL migration/concurrency and query budgets, then review the Arabic editor/reviewer/public flows in the browser. The route registration, immutable rows on production dialects, current cache rollout and stale legacy offline caveat are not claimed accepted by source authorship.

External-system integrations, provider activation, remote push/PR/CI, merge and deployment remain deferred. The local candidate does not supply a publisher coordination lease. Cross-system organizer authorization in enforced integration mode, campaign retention/deletion policy, historical offline rollout and any future cross-site/paid advertising contract remain explicit integration/product decisions outside this local workflow.
