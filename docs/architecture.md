# Architecture and agreed decisions

[Back to README](../README.md)

This records the agreed target design and dated decisions. Implementation and
deployment status are separate; proposals are in [API proposals](api-proposals.md)
and [deployment planning](deployment.md). The agreed Files route baseline stays
in the [README](../README.md#files-development-reference--agreed-2026-10-13).

## Agreed overall architecture

| Component                 | Responsibility in the target design                                                                                                                      |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Debian server             | Hosts the Arca backend, private database, and storage processing.                                                                                        |
| React + Tailwind frontend | Provides the browser interface for authenticated file management, version history, and storage reporting.                                                |
| Django backend            | Enforces ownership, permissions, quotas, and capacity checks; manages files, redundancy, compression, verification, and restoration.                     |
| MySQL                     | Stores application accounts and file, folder, version, and protection metadata. File contents remain on storage.                                         |
| Primary storage           | Holds current original files in real directories and filenames matching the web tree within each user's configured storage root.                         |
| Secondary storage         | Holds verified recoverable redundant representations and compressed xdelta3 version deltas. Redundant copies are compressed selectively when worthwhile. |
| User access               | Public HTTPS access with application authentication and per-user permissions. The public entry point's location and route remain undecided.              |
| Administration            | Private SSH through Tailscale; MySQL remains private. NAS users do not require Linux/SSH accounts.                                                       |

The current deployment has four application users with equal fixed quotas:
each receives one quarter of the configured allocatable storage budget. The
budget and exact quota size have not yet been specified. Confirmed 2026-11-25:
quotas count the full logical size of every retained file version, including
current files, history and deleted-but-retained files.

Confirmed 2026-10-09: the dashboard shows whole-NAS totals, with the logged-in
user's personal quota shown separately. Aggregate totals do not grant access to
other users' filenames or file contents; file browsing and details still follow
ownership and permissions.

Storage capacity is fixed. User separation is logical through ownership,
permissions, storage roots, and quotas, rather than separate physical partitions.
Operators prepare and mount storage; disk administration through the Arca UI
is out of scope. Equal quotas do not remove capacity checks for temporary
processing space and secondary storage.

Arca provides application-managed redundancy, not RAID1. Primary and secondary
capacities may differ; a smaller secondary drive does not guarantee complete
protection. Protection coverage counts original bytes with verified recoverable
redundant copies, not compressed bytes consumed on secondary storage.

Version history is linear. Generate xdelta3 binary deltas, losslessly compress
those deltas for storage, decompress before application, and verify restored
file bytes using SHA-256. Agreed 2026-10-23: keep the latest complete file on
primary storage and use reverse deltas to reconstruct older versions, such as
`v3 -> v2 -> v1`. Zstandard was selected on 2026-10-26 as the initial
compressor for both version deltas and selectively compressed redundant copies.
This is agreed design, not implemented and verified versioning or compression. Version history and
current-file redundancy are separate responsibilities.

Confirmed 2026-10-26: start with Zstandard for both redundant-file
compression and lossless compression of generated xdelta3 version deltas.
Reusable compression/decompression functions belong to `storage`; `versions`
calls them after delta generation and before delta application. Redundant-copy
compression remains selective. That algorithm choice left selection open;
the agreed rule is recorded under the 2026-10-31 reconfirmation.
Compression level remains adjustable and should
be evaluated against storage savings and server resource use. A later algorithm
change is an option for evaluation, not a selected replacement or an automatic
migration; existing compressed data must remain readable. Limited secondary
capacity does not guarantee that current redundant copies and all retained
history fit. This is agreed design, not implemented and verified compression.

## Agreed version-delta layout — 2026-10-30

Confirmed 2026-10-30: compressed reverse deltas use a configurable
`VERSION_STORAGE_PATH` on secondary storage, with this layout:
`user-{owner_id}/file-{file_id}/v{version_number}.delta.zst`.
The version number names the older target: `v1.delta.zst` reconstructs v1
from v2. The latest complete file stays on primary storage. Record `delta_path`
relative to `VERSION_STORAGE_PATH`; use stable user/file IDs so renaming or
moving a file does not relocate its history. The actual disk path and server
configuration remain operator choices. This is an agreed layout, not evidence
that storage configuration or replacement/history integration is implemented
and verified. It does not establish a retention or purge policy.

```text
VERSION_STORAGE_PATH/
└── user-7/
    └── file-42/
        ├── v1.delta.zst
        └── v2.delta.zst
```

## Agreed redundant-copy selection — reconfirmed 2026-10-31

Reconfirmed 2026-10-31: the user identified the redundant-copy rule as
an existing agreement from the team's first meeting (meeting date unspecified).
Generate a Zstandard candidate using an adjustable compression level and compare
its actual byte size with the original. Keep the compressed representation only
when it is strictly smaller; otherwise store an uncompressed redundant copy,
including when sizes are equal. Read back the chosen redundant representation,
decompress it if needed, and verify the recovered original bytes against the
original SHA-256 before marking that file content as protected. Keep the
primary original unchanged. No extra percentage or minimum-byte savings margin
beyond strictly smaller has been agreed. This selection rule applies to
redundant copies; generated xdelta3 version deltas continue using Zstandard.
This records agreed behavior, not implemented or verified redundancy processing.

## Frozen Django app organisation — confirmed 2026-10-10

The current FYP scope uses exactly six custom Django apps: `accounts`,
`files`, `quotas`, `versions`, `storage`, and `dashboard`. The user requested
checking this list against the recorded core scope; every recorded core
application responsibility has a home in the mapping below. Adding another
custom app requires a deliberate scope revision. This freezes the app list and
responsibility boundaries, not unresolved algorithms, models, API contracts,
or deployment decisions. It does not authorize application-code changes.
Source present on 2026-10-31: `accounts`, `files`, `versions` and `storage`
are registered; `quotas` and `dashboard` remain planned. App registration does
not mean all responsibilities are implemented.

Implementation update, 2026-11-06: the combined branch retains Files and account
session APIs and the existing dashboard storage/system endpoints. Dashboard
views, routes and tests now live in the registered `dashboard` app; `accounts`
owns authentication and account information. Protection/compression aggregates
and quota enforcement were still incomplete at that review. This records partial implementation,
without changing the target responsibilities or approving additional metrics or
schemas.

Implementation update, 2026-11-18: quota assignment, `GET /api/me/quota/` and
upload/replacement enforcement are integrated on the reviewed branch. The
implementation sums retained logical full-version sizes; the team's final
accounting basis and deployment budget remain unconfirmed. Dashboard
protection/compression aggregates remain incomplete.

Implementation update, 2026-11-25: dashboard protection and compression now
aggregate active current files using recorded verification and copy availability.
Server uptime is returned separately from process uptime. Whole-NAS integrity
check results remain unmeasured. Personal quota uses the existing account-scoped
endpoint; logical version-size accounting is approved and the budget remains
unresolved. See [dashboard and quota API](dashboard-quota-api.md).

Dashboard schemas and collection behavior remain [API proposals](api-proposals.md);
reviewing those designs does not authorize implementation.

| Frozen custom app | Responsibility within current scope                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `accounts`        | Application users, login/logout, current-user information, and account administration for the fixed four-user deployment.                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `files`           | File/folder metadata and ownership; browsing, search, filtering, upload/download, rename, move, and delete; keep primary files/directories and metadata consistent.                                                                                                                                                                                                                                                                                                                                                                                                   |
| `quotas`          | Four equal fixed limits, usage and remaining allowance, and enforcement shared by storage-changing operations. Include current files, retained versions, and deleted-but-retained files; logical full-version accounting approved 2026-11-25.                                                                                                                                                                                                                                                                                                                                          |
| `versions`        | Linear version metadata, xdelta3 delta generation/application, lossless compression after delta generation, decompression before application, historical download/reconstruction/restoration, and SHA-256 validation of actual reconstructed file bytes. Reuse compression primitives. Latest complete primary file plus reverse deltas agreed 2026-10-23; Zstandard initially selected 2026-10-26 for post-delta compression; historical restoration semantics remain undecided.                                                                                     |
| `storage`         | Configured primary/secondary paths and capacity checks, including processing space; selective-compression decision logic (compare actual Zstandard candidate sizes with original sizes, retain compressed only when strictly smaller, otherwise retain uncompressed); reusable lossless compression/decompression functions; redundant-copy creation and metadata, protection/verification state, SHA-256 integrity checks, and current-file recovery. Zstandard initially selected 2026-10-26; keep-if-smaller and SHA-256 verification rule reconfirmed 2026-10-31. |
| `dashboard`       | Whole-NAS storage/protection/compression statistics, integrity summaries, root greeting/status message, two main protection layouts, and authorized unprotected-file preview. Personal quota comes from `quotas` separately. The separate proposed CPU/RAM/uptime endpoint belongs here; field names, metrics collection, caching, and refresh intervals remain proposed.                                                                                                                                                                                             |

Permissions are enforced wherever a file/folder/version is accessed, not only
at login. Quota checks apply to all operations that change retained storage.
Delta, compression, verification, and recovery processing belong in service
functions separate from API views; utility code may be shared without creating
one app per algorithm. Dashboard code reads the authoritative states produced
by the other components rather than owning duplicate protection/usage state.

The selective-compression decision is an explicit core responsibility of
`storage`, alongside the compression/decompression primitives. `files` initiates
the storage workflow during upload; `versions` owns delta generation/application
and calls reusable compression primitives. `dashboard` reads their recorded
results. A separate compression, folders, permissions, recovery, or system app
is not required. Worker/command/service modules can live in these six apps;
execution scheduling and infrastructure dependencies remain to be decided.

Ownership/authorization checks, path/name validation, quota enforcement,
capacity checks, safe handling of failed operations, and metadata/filesystem
consistency are obligations of the relevant operations across these apps.
Upload replacement and deletion semantics, quota byte accounting, additional
compression-policy tuning, frontend session/CSRF integration, exact
API contracts, and public ingress/deployment remain unresolved; freezing the
app list does not select them or add stretch features.

`config` remains the Django project configuration and URL-routing package.
Existing `django.contrib` apps supply framework facilities. MySQL and xdelta3
are supporting software, not Django apps. Notifications, public registration,
and disk-administration apps are not required by the agreed current scope.
