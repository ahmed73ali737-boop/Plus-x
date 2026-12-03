# Published commercial plans

Expose an anonymous bounded, code-ordered cursor listing of latest immutable published snapshots. Explicitly project only public fields, never draft/source revisions. Add an Arabic accessible /plans view with exact minor-unit pricing, features/limits, informational disclaimer, account links, empty/error/retry and pagination. Add public navigation.

Implementation sequence: add API privacy/version/pagination and Chromium coverage; implement repository query/application projection/route; implement page and navigation; run focused SQLite and real Chromium checks; hand off PostgreSQL, port declaration and API snapshot integration to coordinator. No billing or remote actions.
