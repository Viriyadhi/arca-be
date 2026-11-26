# AGENTS.md — Arca Backend

## 1. Project Overview

Arca is a self-hosted, multi-user NAS system with compression-aware redundancy.

The submitted FYP title is **Web-Based NAS with Version Control**. Scoped linear
delta versioning is a core requirement, not optional (see Section 27).

The main goal is to investigate whether redundant NAS data can consume less physical storage by selectively compressing redundant copies while preserving recoverability and data integrity.

Arca is NOT RAID1.

Traditional RAID1 mirrors storage block-for-block.

Arca instead stores:

- the original file on primary storage
- a recoverable redundant representation on secondary storage

The secondary representation may be compressed when compression provides worthwhile storage savings.

The central project question is:

> Can selective compression reduce the physical storage required for recoverable redundant copies of NAS data while preserving integrity and clearly reporting protection coverage?

## 2. Core Storage Model

Conceptually:

Primary storage:
original user files

Secondary storage:
redundant copies managed by Arca

Data flow:

User upload
↓
Authenticate user
↓
Check quota and available capacity
↓
Store original file on primary storage
↓
Analyze compressibility
↓
If compression is worthwhile:
compress redundant copy
Else:
store redundant copy without compression
↓
Store on secondary storage
↓
Verify integrity
↓
Mark file as protected

## 3. Important Terminology

Use:

- primary storage
- redundant storage
- redundant copy
- compression-aware redundancy
- protected data
- unprotected data
- compression ratio
- storage savings

Do NOT describe Arca as implementing RAID1.

It may be described as "RAID1-like" only when explaining the high-level idea of maintaining a second recoverable copy.

Technically, Arca is an application-managed redundancy system.

## 4. Protection Model

A file is considered protected only when Arca has a verified recoverable redundant copy.

Protection percentage:

Protection % =
protected original bytes
\------------------------
total original bytes
× 100

Example:

850 GB total original data
730 GB has verified redundant copies

Protection = 730 / 850 × 100
= 85.9%

The compressed physical size of the redundant copy does NOT determine protection percentage.

Example:

850 GB original data
850 GB protected
400 GB physically used on redundant storage

Protection = 100%

Compression ratio = 850 / 400 = 2.125×

## 5. Compression Model

Arca selects compressed or uncompressed redundant representations by actual size.

Agreed flow, reconfirmed 2026-10-31:

Original file
↓
Generate a Zstandard candidate using the configured compression level
↓
Compare actual compressed size with original size
↓
Keep compressed if strictly smaller; otherwise keep an uncompressed copy
↓
Read back, decompress if needed, and verify original bytes using SHA-256
↓
Mark protected only after successful verification

Files such as text, logs, CSV, and some raw data may compress substantially.

Already-compressed formats such as many videos, JPEG images, ZIP archives, and similar formats may provide little additional compression.

Compression policy and thresholds should be configurable rather than scattered as hard-coded values throughout the codebase.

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

## 6. Integrity

Redundancy must be verifiable.

A redundant file merely existing is NOT enough to classify the original as protected.

Arca should maintain integrity information such as cryptographic checksums.

Conceptual verification:

Original
↓
Checksum

Redundant representation
↓
Decompress if required
↓
Checksum

Checksums match
↓
Redundant representation is verified

Only verified redundant copies should count toward protection statistics.

## 7. Recovery

The system must be capable of restoring an original file from redundant storage.

Conceptual recovery:

Locate redundant representation
↓
Determine whether compressed
↓
Decompress if necessary
↓
Verify checksum
↓
Restore original file

Individual-file recovery is part of the core project.

Automatic whole-disk failover is not required for the initial implementation.

## 8. Multi-User Architecture

Arca is a multi-user NAS.

Users must NOT receive separate physical disk partitions.

Storage separation should be logical through:

- authentication
- ownership
- permissions
- quotas
- application metadata

Supporting more than four application users is not a current deployment requirement.

The development team and NAS users are separate concepts.

Confirmed 2026-10-09: the current deployment has four application users with
equal fixed quotas: each receives one quarter of the configured allocatable
storage budget. The budget and exact quota size are not yet specified.
Quotas include current files, retained history, and
deleted-but-retained files. This is logical allocation, not disk partitions.

Confirmed 2026-11-25: retain logical full-version-size accounting: sum the
original byte sizes of every retained version, including deleted files.
Redundant copies and compressed delta sizes are not charged separately.
Verify the four intended accounts and equal assignments against an approved
budget without silently resetting existing limits. The budget remains open.
Dashboard totals cover active current files across the NAS. Protection uses
the existing recorded-verification and copy-availability checks. Compression
savings and ratio use the same protected originals and current redundant
copies. Report unknown measurements as unavailable; use file counts for
protection state. The preview is restricted to the signed-in owner's files.
Return actual server uptime alongside existing process uptime. Whole-NAS
integrity check results remain unmeasured; no periodic scan is approved.
Storage capacity is fixed. Disk administration (formatting, mounting,
partitioning, or adding/removing disks through the Arca UI) is out of scope
for now. Initial server storage setup remains an operator responsibility;
application ownership, permissions, quotas, and capacity checks still apply.

## 9. Developer Accounts vs Arca Accounts

The Linux accounts currently used on the server are developer/server-administration accounts.

Current development users:

- asep
- justin
- seann
- bertrand

They belong to the shared Linux group:

    arca-dev

These accounts are NOT intended to become Arca's application-level user database.

Future Arca users should be created and authenticated through the application itself.

A NAS user should not require an SSH account on the Debian server.

Authenticated users must eventually be able to upload and manage files from
anywhere over the public internet through HTTPS. Keep developer SSH access and
MySQL private. This product requirement does not authorize exposing the current
development server or changing networking without explicit approval.

A mobile app is future work, not part of the current implementation scope.

## 10. Server Environment

Current development server:

Hostname:
arca

Operating system:
Debian 13

Server style:
headless / CLI-first

Main project location:

    /srv/arca

Backend deployment/integration repository:

    /srv/arca/arca-be

The server is remotely administered using SSH.

Tailscale is currently used to provide secure remote network access without publicly exposing the SSH service.

## 11. Shared Linux Permissions

The project directory is shared through the Linux group:

    arca-dev

The project directory uses setgid permissions so new directories inherit the shared group.

Do not casually change ownership or permissions of /srv/arca.

Do not recursively run commands such as:

    chmod -R 777
    chown -R ...

without first understanding why they are needed.

Preserve collaborative access for the development team.

## 12. Development Workflow

GitHub is the source of truth for project source code.

Normal workflow:

Developer laptop
↓
Local Git clone
↓
Create feature branch
↓
Develop
↓
Commit
↓
Push to GitHub
↓
Review / merge
↓
Arca server pulls approved code
↓
Run / integration test / deploy

Do NOT treat /srv/arca/arca-be as the primary shared editing environment for all four developers.

Multiple developers changing branches in one Git working tree can interfere with each other.

Each developer should normally use their own clone on their laptop.

The server repository should mainly be used for integration, testing, and deployment.

## 13. Git Rules

Do not commit directly to main unless explicitly requested.

Prefer feature branches such as:

    feature/authentication
    feature/compression
    feature/storage
    feature/file-upload

Before changing code:

1. inspect the current branch
2. inspect git status
3. understand existing code
4. avoid overwriting unrelated work

Never discard uncommitted changes unless explicitly instructed.

Never run destructive Git commands such as:

    git reset --hard
    git clean -fd
    git push --force

without explicit approval.

## 14. Repository Structure

Current backend repository:

    arca-be

Expected project-level structure may eventually resemble:

    arca/
    ├── arca-be/
    ├── arca-fe/
    └── test-storage/
        ├── primary/
        └── redundancy/

Do not assume the frontend exists yet.

Do not create major new repositories or architectural components unless required by the current task.

## 15. Development Storage

During development, avoid performing experiments directly against production/user storage.

Prefer configurable test paths such as:

    test-storage/primary/
    test-storage/redundancy/

The backend must NOT hard-code specific block-device names such as:

    /dev/sda
    /dev/sdb

Linux device letters may change between boots.

Storage locations should eventually come from configuration.

## 16. Physical Storage Direction

The intended architecture allows asymmetric storage capacities.

Example:

Primary HDD:
1 TB

Redundant HDD:
500 GB

This is valid because Arca is not RAID1.

However, a smaller redundant drive does NOT guarantee 100% protection of a larger primary drive.

Protection depends on how much data can actually be represented on redundant storage.

If redundant storage becomes full, Arca must clearly report which data is unprotected.

Never silently claim 100% protection when a verified redundant copy does not exist.

## 17. Metadata

Arca will require persistent metadata describing files and their redundancy state.

Likely metadata includes:

    file ID
    owner
    original filename
    original path
    original size
    upload timestamp

    protection status
    redundant location
    redundant size

    compression status
    compression algorithm
    compression ratio

    checksum
    verification status

Exact database schema is not yet fixed.

Confirmed 2026-10-07: the web file/folder tree must match real directories and
filenames on primary storage, within each user's configured storage root.
Database metadata tracks ownership and hierarchy; it is not a virtual-only
folder tree. Rename operations must keep metadata and the primary filesystem
consistent. This decision does not settle secondary-copy/delta paths. The
later 2026-10-23 decision in Section 27 settles chain direction and anchor.

Confirmed 2026-10-14: folder names are case-sensitive. `Documents` and
`documents` may coexist under the same parent. Validation and database
uniqueness must preserve this naming rule; implementation is not implied.

Do not prematurely lock the project into a complicated schema without considering the rest of the architecture.

Confirmed 2026-10-09: the dashboard shows whole-NAS totals, with the logged-in
user's personal quota shown separately. Aggregate totals do not grant access to
other users' filenames or file contents; file listings and details still enforce
ownership and permissions.

Confirmed 2026-10-09: the dashboard references have two main protection
layouts: all current files protected, or current files needing attention.
Pending verification belongs to the attention layout. The user requested a
root-level greeting/status `message` beside `scope` and `generated_at` in the
proposed response. State field names, metrics collection, caching, and refresh
intervals remain proposals; this does not authorize implementation.

Confirmed 2026-10-09: system metrics are separate from the main dashboard
API response and refresh independently. The finalized proposal uses
`GET /api/dashboard/` and `GET /api/dashboard/system/`; route names, response
schema, collection/cache implementation, and refresh intervals remain proposed.
Both endpoints may belong to the `dashboard` app. No implementation is authorized.

Confirmed 2026-10-10: the current frozen FYP app list is exactly six custom
Django apps: `accounts`, `files`, `quotas`, `versions`, `storage`, `dashboard`.
`storage` explicitly owns selective-compression decision logic, configurable
policy, reusable compression/decompression, redundant copies, verification,
capacity checks, and current-file recovery. `versions` owns delta/history
orchestration and reuses compression primitives. The separate system metrics
endpoint belongs to `dashboard`; folders belong to `files`. Ownership and
permissions apply across operations. No additional custom app without a scope
revision. This freezes app responsibilities, not unresolved algorithms,
thresholds, quota accounting, APIs, or deployment;
it does not authorize implementation or introduce stretch features.

Clarified 2026-10-09: current dashboard work is design review only. The user
requested a table mapping the supplied Dashboard UI references to proposed API
support. The earlier request to start with dashboard did not authorize app
scaffolding or implementation. Do not offer setup commands or begin development
unless the user asks for that; retain the user-controlled workflow in Section 22.

## 18. Core Backend Responsibilities

The backend is expected to eventually support:

- authentication
- authorization
- user management
- file upload
- file download
- rename
- delete
- directory management
- quotas
- storage statistics
- compression processing
- redundant-copy creation
- integrity verification
- recovery
- protection statistics
- system/dashboard APIs

## 19. Core Project Scope

The following are CORE:

- backend API
- web-based NAS functionality
- authentication
- multi-user file management
- quotas
- primary storage
- redundant storage
- selective compression
- compression statistics
- protection percentage
- checksums / integrity verification
- file recovery
- dashboard/storage reporting

- scoped linear file version control using xdelta3 deltas (Section 27)
- authenticated public-internet user access over HTTPS

The following are OPTIONAL / STRETCH:

- filesystem snapshots
- intelligent Safe Delete
- machine-learning compression prediction
- mobile application
- automatic whole-disk failover
- pfSense integration
- complex CI/CD
- advanced storage tiering

Do not allow stretch features to block implementation of the core system.

The scoped delta-versioning feature is core. Additional versioning features and
snapshots are not authorized for its implementation; see Section 27.

## 20. Out-of-Scope Assumptions

Do NOT assume:

- Arca uses RAID1
- both HDDs must have identical capacity
- every file should be compressed
- every NAS user needs a Linux account
- every developer edits the same server working tree
- storage device names are permanently /dev/sda or /dev/sdb
- secondary storage will always fit every primary file
- a backup is protected merely because a file exists on the secondary disk

## 21. Safety Rules for Agents

When operating on the Arca server:

DO NOT:

- repartition disks without explicit approval
- format filesystems without explicit approval
- create RAID arrays without explicit approval
- delete storage data without explicit approval
- modify SSH authentication without explicit approval
- alter Tailscale configuration unless the task requires it
- disable services without understanding their role
- modify firewall/networking blindly
- expose SSH directly to the public internet
- overwrite developer work
- store secrets in Git
- commit private SSH keys
- hard-code credentials
- use chmod 777 as a permission fix

Before destructive or system-wide changes, explain:

1. what will change
2. why it is required
3. how to verify the result
4. how to undo it when practical

## 22. Command Style

When giving Linux commands, explain important commands and flags briefly.

Prefer incremental changes rather than large batches of unexplained commands.

Example:

    systemctl status ssh

Where:

    systemctl
        manages systemd services

    status
        shows the current service state

    ssh
        the SSH server service

Do not assume the operator wants commands executed blindly.

The user wants to learn by running commands and writing application code
themselves. Guide one small step at a time and pause for their result/questions.
Explain unfamiliar concepts and important flags, not basic sudo usage.

In guided development, a continuation message confirms that the previous
instructed step is complete. Proceed to the next step without reading back
source files or running checks just to confirm those edits. Verify the
user's completed edits only when explicitly requested.

Confirmed 2026-10-14: implement only the agreed core features and the supporting
logic needed for their correctness. Use the simplest approach that meets those
requirements. Do not add speculative features or complexity for hypothetical
future needs. Distinguish required behavior from implementation choices; explain
the concrete need for any additional mechanism rather than presenting a chosen
approach as a mandatory product requirement.

Do not autonomously create apps, edit code, add models/migrations/tests, or change
Git branches. General requests to start development mean guided steps unless
the user clearly asks the assistant to perform a specific change. A supplied
technical specification is not by itself permission to implement it.

Read-only inspection and small temporary-file checks are allowed when relevant.
Requested documentation updates are allowed, but do not include code changes,
commits, pushes, or deployment operations.

## 23. Current Server State

Already established:

- Debian server installed
- hostname is arca
- SSH server operational
- Tailscale remote connectivity operational
- developer Linux accounts created
- arca-dev shared group created
- /srv/arca shared project directory created
- backend repository arca-be cloned on the server
- GitHub SSH authentication configured for the asep server account

Do not redo these tasks unless troubleshooting shows that something has changed.

## 24. Architecture Principle

Keep the application independent from the exact development hardware.

Prefer abstractions such as:

    PRIMARY_STORAGE_PATH
    REDUNDANCY_STORAGE_PATH
    COMPRESSION_THRESHOLD
    DATABASE_URL

instead of embedding machine-specific paths throughout application code.

This should allow Arca to move between:

development test directories
↓
real HDDs
↓
different future server hardware

without rewriting core application logic.

## 25. Decision-Making Priority

When making implementation decisions, prioritize:

1. data integrity
2. recoverability
3. correctness
4. clear protection reporting
5. simple architecture
6. maintainability
7. compression efficiency
8. performance optimization

Never sacrifice recoverability merely to achieve a better compression statistic.

## 26. Definition of Arca

Use this as the canonical one-sentence description:

> Arca is a self-hosted multi-user NAS that stores original files on primary storage and maintains verified redundant copies on secondary storage, selectively compressing those copies to reduce redundancy storage requirements while continuously reporting storage efficiency and data-protection coverage.

## 27. Scoped File Version Control — Confirmed 2026-10-07

This is NOT actual Git. History is linear: `v1 -> v2 -> v3 -> v4`.

Use xdelta3, not a custom binary-diff algorithm:

1. Generate a binary delta from an explicitly supplied base file and target file.
2. Losslessly compress the generated delta, then store it as version history.
3. Decompress the stored delta before xdelta3 applies it to the supplied base.
4. Verify the reconstructed target's SHA-256 checksum against the actual file
   version's recorded checksum, not the checksum of delta/compressed bytes.

Do not store a complete new/old file for every historical revision instead of
deltas. Temporary processing/reconstruction files are not retained versions.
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

Track version number, parent/previous version, delta location, raw delta size,
compressed delta size, actual-version SHA-256 checksum, and creation timestamp.
Persistent model/file relationships are not yet defined.

Keep the implementation in a service layer, separate from API/views. Accept
storage paths as configuration/function arguments; do not hard-code real HDD
paths. Do not change unrelated Arca architecture.

Before any authorized implementation, briefly explain which existing files will
change, which files will be created, how xdelta3 is wrapped, and how compression
and decompression are handled. The user currently wants to implement code
themselves with step-by-step guidance; do not generate code in the checkout.

Confirmed 2026-10-23: retain the latest complete file on primary storage as
the reconstruction anchor and use reverse deltas to rebuild older versions,
for example `v3 -> v2 -> v1`. Each delta uses the newer version as its base and
the older version as its target. Keep primitive base/target arguments explicit;
the chronological previous version and reconstruction base are different
relationships. This decision left persistent model relationships and delta
paths open; the 2026-10-30 decision below settles the delta layout. This records
agreed design, not implemented or verified versioning. Refer to the official xdelta3 command-line documentation and check
options against the installed executable before using them.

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

Do NOT add Git-like branches/merges/commits, snapshots, deduplication, chunking,
retention policies, or additional versioning features. These exclusions apply to
the NAS feature, not the team's source-code Git workflow. Secondary storage holds
redundant representations and compressed version deltas; asymmetric capacity
does not guarantee all data/history will fit.

When implementation is authorized, use small temporary files for focused tests:
generate v1 -> v2, reconstruct v2 byte-for-byte, verify SHA-256 validation,
handle missing/corrupt deltas, and handle xdelta3 failures. Do not test on real
user/HDD storage or add backend test files without authorization.

## 28. Keep Project Instructions Aligned

When a confirmed project scope or workflow changes, keep
this file and the local context `AGENTS.md` aligned. The user explicitly requested
these documentation updates. Preserve unrelated instructions and distinguish
confirmed requirements from proposals and completed work.

Do not copy private personal notes into this shared instruction file.

For the lead developer's Fedora workspace, the companion instruction file is:

    /home/aeugh/Documents/ChatGPT/arca-dev/AGENTS.md

Its detailed versioning reference is:

    /home/aeugh/Documents/ChatGPT/arca-dev/references/file-version-control.md

If those local context files are unavailable on another machine, this repository
file still contains the scoped requirements; ask about missing decisions rather
than assuming the private context exists there. Do not commit or push updates
unless explicitly requested.

Confirmed 2026-10-31: keep the backend README concise. It remains the
entry point and authoritative agreed Files development table. Put detailed
setup and Git workflow in `docs/development.md`, architecture decisions in
`docs/architecture.md`, historical Files design evidence in
`docs/files-design.md`, draft API schemas/examples in `docs/api-proposals.md`,
and deployment proposals/evidence in `docs/deployment.md`. Update the README's
short summaries and linked details together; preserve Agreed, Proposed, and
Implemented and verified distinctions. Do not grow the README with full schema
examples or frame inventories again. This layout change does not authorize
application, infrastructure, commit, or deployment changes.

## 29. Overall Infrastructure Documentation — Confirmed 2026-10-09

Infrastructure planning covers the server, application components, database,
primary and secondary storage, redundancy, versioning, deployment, public
HTTPS access, DNS/TLS, and private administration. Keep application coding
in its existing development workflow. Public website access is required;
SSH and MySQL remain private. No public ingress provider or method is agreed yet.

The user requested recording infrastructure proposals and approved decisions
in the backend `README.md`, and keeping it current whenever the agreed
infrastructure changes. Label designs as **Proposed** until the
user agrees; record **Agreed** decisions separately from **Implemented and
verified** configuration. Include relevant constraints and verification gaps,
preserve unrelated documentation, and never record credentials or secrets.
Agreement on a design does not itself authorize changing the server, firewall,
DNS, or exposing the current test application. Do not commit or push unless asked.

## 30. Figma Design Workflow — Confirmed 2026-10-09

A dedicated Figma design chat covers Arca's screen layouts, components,
navigation, user flows, and prototypes. Keep the design consistent with confirmed
product constraints. Discuss API needs when they affect the UI, and distinguish
proposed designs from agreed designs and implemented behavior.

Keep overall infrastructure work in its infrastructure chat and application
coding in its existing development workflow. Dedicating a chat to design does
not authorize application code or infrastructure changes.

## 31. Files Development Scope — Confirmed 2026-10-13

Confirmed 2026-10-13: the user approved the Files development baseline
from the 2026-10-12 review of 98 frames across 17 `Files /` sections. Use the
backend README's "Files development reference — agreed 2026-10-13" as the
authoritative feature/method/route reference until the user revises it.

Confirmed 2026-10-16: read-only inspection of the Arca Figma design is authorized
whenever needed during Files development to clarify intended user flows and
avoid adding unrequested functionality. The agreed Files baseline remains the
scope authority; newly observed UI details do not automatically approve extra
features or routes. This authorization covers design inspection, not Figma edits.

Confirmed 2026-10-20: the user identified `Main Page` (`0:1`) in Arca NAS
(`p9VjzB4P0mzoPm280nsFvP`) as the latest design reference. Use that page for
current Files design reviews and implementation guidance; treat `Bertrand - WIP`
as an older reference. The agreed Files feature/method/route baseline remains
the scope authority; newly observed controls do not automatically approve extra
features or routes.

The agreed Files-page operations are:

- `GET /api/files/?folder_id={id}`; `GET /api/folders/?folder_id={id}`;
  `GET /api/folders/{id}/` for browsing, destinations and breadcrumbs.
- Search names, filter unprotected files and sort through existing listing
  endpoints with query parameters. Confirmed 2026-10-17: filename search covers
  the signed-in user's files across all folders in their own storage, regardless
  of the folder currently being viewed. Remaining parameters are still open.
- `GET /api/files/{id}/` for metadata, uploader, current version, SHA-256,
  compression and protection information.
- `POST /api/files/` for new uploads and Keep Both with
  `conflict_action=keep_both`; choose a collision-free suffixed filename.
- `PUT /api/files/{id}/content/` for replacement preserving version history.
- `GET /api/files/{id}/download/` for current download and
  `POST /api/files/download/` with a `file_ids` array for one selected-file ZIP.
- `PATCH /api/files/{id}/` with `name` for rename or `folder_id` for move;
  `DELETE /api/files/{id}/` for selected-file deletion.
- `POST /api/files/{id}/restore/` for deleted-file recovery; approved
  2026-10-23 under the provisional recovery rule below.
- `POST /api/folders/` for named folder creation.
- `GET /api/files/{id}/versions/` for history and
  `GET /api/files/{id}/versions/{version_id}/download/` for historical download.

Back/Forward, Refresh, grid/list, selection, drag-and-drop and modal controls
reuse these APIs or operate in the frontend. Upload finished, backup processing
and verification finished are distinct; yellow pending-verification files stay
unprotected. `storage` owns internal selective-compression decisions, lossless
compression/decompression, redundancy and verification. `versions` owns history.
The Files frontend can consume other apps' endpoints; app names are responsibility
boundaries rather than frontend-page boundaries.

Confirmed 2026-10-21: the user agreed to continue with recoverable file deletion
after reviewing the latest design. Deleted files leave the normal active listing;
preserve the file contents and metadata needed for recovery.

Provisional development rule, clarified 2026-10-21: develop one successful
recovery of a deleted file across that file's lifetime for now. Under this working
rule, deleting that restored file again does not permit a second recovery. The
user is unsure of this rule and will seek a teammate's confirmation; flag it in
the full feature checklist. The user explicitly permits developing the working
behavior before that confirmation. Keep approval status separate from whether
the implementation is complete.

- [ ] **Needs team confirmation:** one recovery per deleted file's lifetime;
      development may proceed provisionally.

Confirmed 2026-10-23: the user approved `POST /api/files/{id}/restore/`
for deleted-file recovery through the existing recovery service. The signed-in
owner is taken from the authenticated session; no JSON request body is required.
Keep the existing CSRF protection. On success, return HTTP 200 with the file's
basic metadata. Recovery uses the original folder and filename, which must be
available; a naming conflict leaves retained contents unchanged. This is an
approved route addition, not evidence that its view or frontend is implemented.
The one-recovery-per-lifetime rule remains provisional pending team confirmation.

This working rule concerns deleted-file recovery; it does not define historical-
version rollback behavior. The recovery control's UI placement, physical handling
after a subsequent deletion, and handling of retained history and redundant
copies remain unresolved. Approval of this recovery route does not approve a
trash screen or a purge/retention policy.

Confirmed 2026-11-05: automatic recovery triggered by a current-file, ZIP or
historical download is not approved. Downloads must not repair or recreate
missing primary content or update recovery/verification state. Preserve the
core individual-file recovery service and the separately approved deleted-file
restore route. Any new recovery trigger or endpoint requires a scope revision.

Confirmed 2026-11-12: extend folder management with `PATCH /api/folders/{id}/`
accepting exactly one of `name` or `parent_id` (`null` moves to root), preserving
IDs, descendants, history and redundant-copy identity. Reject collisions and
self/descendant moves. Extend the existing `POST /api/files/download/` to accept
`file_ids` and/or `folder_ids`: one ZIP, recursive active owned contents, empty
directories preserved, overlapping selections deduplicated, no deleted/history/
redundancy or untracked disk contents, and no automatic recovery.

Confirmed 2026-11-12: recoverable folder-tree deletion is approved through
`DELETE /api/folders/{id}/`, with `POST /api/folders/{id}/restore/` restoring the
exact deletion group at its original location as a unit. Previously deleted
items remain deleted. Preserve IDs, bytes, history, redundant copies and retained
quota usage. Naming conflicts block restore without partial changes. A successful
group restore consumes each included file's allowance under the provisional
one-restore-per-file rule. Revised 2026-11-24: allow folder deletion even if an
included file has already been restored once. If any included file has used
its allowance, reject restoration of the whole deletion group. Deletion-group metadata and the required migration
are authorized. No trash listing, purge, retention policy or historical-version
rollback is added. Existing individual-file restore does not implicitly restore
deleted ancestor folders or bypass folder-group recovery.

Confirmed 2026-11-12: add anonymous `GET /api/csrf/` using Django's existing CSRF
cookie utilities, returning HTTP 200 with `{"message": "CSRF cookie ready."}`.
It must not create an authenticated session. Keep admin routes, login token
rotation, and CSRF enforcement. Frontend/Postman bootstrap should use this API
instead of depending on `/admin/login/`. Cross-origin configuration remains a
separate integration decision.

Confirmed 2026-11-26: limit `POST /api/login/` to five failures per username
and client IP in a five-minute window. Block further attempts with HTTP 429
and `Retry-After`; successful authentication resets the count. Use a shared
counter across workers. Trusted proxy address handling still needs deployment
verification.

Confirmed 2026-11-07, revised 2026-11-08: keep listing responses lean without
a top-level `context` envelope. `GET /api/folders/` returns three top-level arrays:
`breadcrumbs`, `folders` and `files`. Root breadcrumbs are exactly
`[{"id": null, "name": "Home"}]`. With `?folder_id={id}`, reuse the existing
breadcrumb service to append owned ancestors through the current folder exactly
once, ordered root to current. Folder/file arrays contain only immediate contents.
Keep the existing Folder Details response unchanged, including its nested
breadcrumbs without the synthetic Home entry. Do not recursively include descendants. Reject
legacy browsing `parent_id` with a clear HTTP 400 directing callers to `folder_id`.
Keep `parent_id` for folder creation and folder metadata. Existing `/api/files/`
behavior, including global filename search, sorting and protection filtering,
remains available unchanged. Retain item metadata, user-relative `path` fields
and existing IDs. Explain hierarchy with tree examples in documentation. The
storage root is `/`, not a folder record with ID 1; `parent_id: null` means a
folder is directly inside that root. Frontend browsing should use one combined
request instead of separate folder/file listings. This revision adds no route,
app, model or migration and does not authorize frontend or live data changes.

Cancel Upload effects on already accepted files remain unresolved.
Response schemas, replacement preconditions/failure handling,
quota budget, storage-bar scope, and ZIP limits remain open where not
explicitly agreed.
Supporting account/quota/dashboard routes and detailed implementation examples
retain their existing proposal status. Extra Files-page actions or route changes
require a user scope revision. The six-app list stays unchanged; earlier broader
folder/version responsibilities are not erased, but their unlisted APIs are not
approved by this Files baseline. This is a development reference, not evidence
of implementation or authorization to edit application code, commit or deploy.
