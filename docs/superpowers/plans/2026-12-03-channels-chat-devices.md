# Channels, chat, devices and FAQ Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for each isolated task; root coordinates integration and review.

**Goal:** Deliver usable tenant channel operations, richer private chat, operational device acceptance and managed FAQ from Arabic screens.
**Architecture:** Domain validation → application ports/use cases → SQL repositories and provisioned adapters. Tenant authority precedes resource locks; accepted external effects and physical evidence are never inferred from configuration.
**Tech Stack:** Existing FastAPI/SQLAlchemy/PostgreSQL/SQLite, browser modules, Playwright and Docker.
**Spec:** docs/superpowers/specs/2026-12-03-channels-chat-devices-design.md

## Global Constraints
Preserve CI gates and existing untracked QA. Isolated agent branches only; root alone publishes after local verification. No external sends, production changes or false physical acceptance. Migrations reserved040 channels,041 chat,042 device acceptance,043 FAQ.

## Review Focus
- Revocation or tenant closure must prevent later private reads/dispatch.
- Lost provider acknowledgement must not be called confirmed delivery or blindly duplicated.
- Private attachment traversal, symlinks, MIME, size and stale permissions.
- Device token rotation invalidates old token and stale acceptance evidence is not carried to new configuration.
- Draft FAQ/another tenant's records must remain private; stale edits and retries safe.

## Tasks
- [x] Channels: tenant_channel delivery domain/port/repository + worker/transport + channels screen. Tests local HTTP contract, retries/consent/scope/disabled defaults. Deliver integration notes and local commit.
- [x] Chat: private attachments/search modules and UI. Tests allowed participant vs outsider/rejoined membership, invalid payload/limits/stream checks. Local commit.
- [x] Devices: readiness/rotation/acceptance modules and UI. Tests stale device token, scoped diagnostics, revision-bound evidence and no synthetic hardware success. Local commit.
- [x] FAQ: tenant_faq modules/API/UI (owner drafts/member published), bounded search/reorder/archive and CAS/idempotency. Test visibility, XSS-safe text, cross-tenant, suspension and lost-ACK.
- [ ] Integrate composition/migrations/nav/help/cache/API artifacts. Execute focused/native/live-browser/full-clean-Docker checks, independent review and fixes, truthful remaining-work document.
- [ ] Expected-head GitHub publication, all PR gates, merge and compare main tree.

## Integration progress
Implemented all four modules and central API/navigation/help/cache/migrations. Local
PostgreSQL focused run: 75 passed without skips; real Chromium communications and
setup journeys passed. Independent review found and fixed verified-phone checks,
authentication after rotation lock waits, and expired delivery claims. Native contention and old-schema upgrade/dump/restore also passed. Final clean
Docker regression and GitHub checks remain in progress; exact final results are
recorded in the publication PR and external source-bound evidence manifest.
