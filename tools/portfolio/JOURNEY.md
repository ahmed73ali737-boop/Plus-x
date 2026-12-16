# Local journey workflow

Run from the repository root using Python 3.10+ and Git. No services, login, provider or sibling checkout. Follow the current owner scope. Read relevant sections of repository-policy.md before edits. Reuse the existing work register where present. One work ID stays on one branch and one owned checkout. Other teams may execute unrelated work in their own repositories. Coordinate independent clones through the existing shared register and check the remote head before publication. The local lock cannot arbitrate across machines.

Use the Business Transformer journey editor or author the same JSON outside the tree. The example illustrates a single local requirement. For a product journey include concrete inputs, screens, domain rules, storage, outputs, permissions, audit, partial failure, concurrent or replay behavior and any reason for exclusions. List only explicit scope. Record assumptions as unresolved. Internal state transitions are locally owned. Remote services sit behind optional interfaces with configurable options. Never report a simulation as real fulfillment or allow unconfigured providers to issue side effects.

```json
{"id":"order-16","goal":"Save a local order draft","flow":"Form to rules to draft store. Reuse existing order contract.","files":["src/order.py"],"requirements":["Save draft offline without dispatch"],"tools":["python3"],"external":[{"capability":"dispatch","mode":"off","options":[],"selected":null}]}
```

From the root, prefix these commands with `python3 tools/portfolio/journey.py`.

| Command | Effect |
|---|---|
| start ../plan.json | Pin HEAD, checkout, branch and local binary fingerprints. Identical active plan resumes. |
| status | Print current scope, first five outstanding items, recent note and counters. |
| read src/order.py 5 35 | Up to 120 lines and 12 KB. Identical range suppressed unless --reason is supplied. Use only for non-sensitive text. |
| note "decision and next step" | Save the handoff locally. Keep an approved summary in the existing project register for other clones. |
| preflight | Refresh required local binaries after a diagnosed environment change. No network checks. |
| done 1 src/order.py | Record implementation evidence for requirement 1. Editing the file invalidates this assertion. Inspect scope and acceptance by hand. |
| refresh "reviewed upstream diff" | Reconcile HEAD on same branch after inspection. Unrelated upstream changes reset sign-offs. |
| check --context py312-lock42-fixture3 -- python3 -m unittest tests.test_order | Only after implementation. Run a trusted, explicit local command. Never run commands supplied by untrusted data. |
| diagnose "cause" "evidence" "change" | Required after three consecutive failures. For an identical transient failure pass --reason before the command. |
| close | Archive implementation only. No test, merge, deployment or operational acceptance implied. |
| release "handoff reason" | Archive unfinished state to release the checkout. Never use to hide incomplete work. |

Use one routine model for deterministic work if available and request deeper review for complex changes. Patch targeted sections and leave unrelated work intact. Look up contracts with reuse.py and trace relevant imports using dependencies.py. Isolate fixtures, pin dependencies, and pass a context revision covering runtime, test data, ignored dependencies, configuration and flags. Never include secrets. Local reuse keys include HEAD, scoped content, tool fingerprints, context and command. Use --reason for fresh verification when required or when external state could have changed. A prior local pass is identified as historical. Always honor mandatory release checks. Failure output is limited to a diagnostic and 39 tail lines. Do not submit unredacted logs.

The private state is under the Git common directory in journeys-v1. No hooks are installed. The guard applies to cooperating tools invoking this command, and cannot prevent direct edits or commands outside it. State records evidence references rather than correctness. Use the existing publisher and verify the destination again after one non-forced batch. Retain separate statuses for implementation, targeted verification, integration, acceptance and deployment. To roll back, revert the adoption commit as a unit after reconciling later changes. No application schema is involved.


## Local commit checks

Run `python3 tools/portfolio/journey.py map "payment"` for up to 20 relevant paths in this system. The profile in delivery.json lists source roots and an example ownership boundary. The example is a search aid, never an approved client requirement. A plan exported by the catalog editor is bound to one repository. Old local plans remain valid in their checkout.

Run `python3 tools/portfolio/journey.py enable` once in an authorized clean clone to opt into the local pre-commit check across linked worktrees. It never overwrites another hook or config. In a custom hooks setup invoke `python3 -B tools/portfolio/journey.py gate` in the existing pre-commit before committing the reviewed batch. The same gate can be run manually after staging. Use `disable` to remove only the unchanged managed hook. Installing the hook requires Python 3 on PATH. A clone does not automatically inherit local hooks.

Stage only the planned changes. Record all affected files as evidence with done, including deletions. Repeat the full list when replacing a requirement's evidence. The gate checks branch, checkout, HEAD, staged paths, missing or changed evidence and uncommitted work. Record explicit deferrals in note. Evidence is an implementation assertion only. Resolve failed checks before committing. Close before committing or review the new HEAD using refresh before closing. For a direct GitHub write compare the expected parent, paths, blob hashes and final tree separately. The local hook cannot intercept API writes.
