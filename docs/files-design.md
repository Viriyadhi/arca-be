# Files design reference

[Back to README](../README.md)

Current contract note (agreed 2026-11-08): the historical review below records
the original two-listing design. Current browsing uses `GET /api/folders/`
with optional `folder_id`, returning top-level `breadcrumbs` and immediate
`folders` and `files` together. Browse breadcrumbs begin with Home (`id: null`),
then ancestors through the current folder once each. Omit `folder_id` for Home.
Folder Details keeps its nested breadcrumbs without synthetic Home.
Legacy GET `parent_id` returns `400`; POST and metadata `parent_id` are unchanged.
See [Files API handoff](files-api.md) for the current contract and migration.

**Current design reference:** `Main Page` (`0:1`) in
[Arca NAS](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS),
identified as the latest page on 2026-10-20.

The reviews below preserve the earlier `Bertrand - WIP` evidence and all 98
frame links. Sample capacities, filenames and warning copy are intentional UI
data. They do not establish storage budgets or prove implemented behavior.
The [README's agreed Files table](../README.md#files-development-reference--agreed-2026-10-13)
is the feature/method/route authority; extra schemas below remain proposals.
Later confirmed decisions override historical open questions: filename search
spans the owner's folders (2026-10-17), deletion is recoverable (2026-10-21),
and the recovery route is approved (2026-10-23). The one-recovery rule remains
provisional. See [architecture](architecture.md) for compression and delta decisions.

## Figma Files prototype review

Review snapshot: 2026-10-11, on the **Bertrand - WIP** page in Arca NAS.
Start the Files review with [Files – Browse](https://www.figma.com/proto/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=165-2&page-id=89%3A2&starting-point-node-id=165%3A2&scaling=scale-down&show-proto-sidebar=1).

| Prototype flow | Review purpose |
| --- | --- |
| Files – Browse | Main entry point for browsing folders and reviewing file interactions. |
| Files – Upload filename conflict | Review the existing-filename upload state. |
| Files – Upload capacity error | Review the insufficient-space upload state. |
| Files – Unprotected backup missing | Review files without a verified redundant copy. |

Back/Forward demonstrate navigation through the sample Research and Archive
folders. Refresh shows feedback while pressed and returns to the same folder
on release; automatic timed closing was not reliable in prototype testing.

Filenames, folder contents, history entries, and operation results are sample
prototype data. The Files storage figure of **250 GB** is mockup data, not a
finalized server capacity or user quota. Prototype interactions and warning
copy do not establish backend/API contracts or prove implemented behavior.

## Files development reference — agreed 2026-10-13

**Agreed development baseline:** the user approved the following feature,
method and route grouping as the final Files scope for now. Use it until
the user approves a revision; future design changes do not silently expand
this baseline. The original visual review and its frame links are retained in this document. This approval does not authorize application-code changes.

[See the authoritative Files table in the README](../README.md#files-development-reference--agreed-2026-10-13).


Back/Forward, Refresh, grid/list, checkboxes, drag-and-drop and modal
controls reuse these APIs or operate in the frontend. Upload finished,
backup processing and verification finished remain distinct; yellow pending
verification remains unprotected. Selective compression belongs to `storage`;
history belongs to `versions`. These are responsibilities within the existing
six apps, not additional apps or manual compression endpoints.

**Approved scope update — 2026-10-23:** `POST /api/files/{id}/restore/`
recovers a deleted file belonging to the signed-in user through the recovery
service. No JSON request body is required; existing authentication and CSRF
protection apply. Return HTTP 200 with the file's basic metadata on success.
Recovery requires the original folder and filename to be available; a naming
conflict leaves retained contents unchanged. This records the approved contract,
not evidence that its API view or frontend has been implemented.

**Provisional rule:** develop one successful deleted-file recovery per file
lifetime for now. The user will confirm this rule with a teammate; flag it in
the full feature checklist independently of implementation progress.

**Still unresolved:** Cancel Upload effects on already accepted files, final
confirmation of the one-recovery limit, the recovery control's UI placement,
handling after a subsequent deletion, and retained history/redundant-copy effects.
Detailed response schemas beyond the recovery contract above, replacement
preconditions, failure semantics and other decisions explicitly listed below
remain open. The agreed table does not add unlisted folder mutation,
historical-restoration or bulk move/delete APIs, a trash screen or a retention
policy to the Files page.

## Design review and supporting implementation proposals — reviewed 2026-10-12

Completed a live visual review of all **98 direct-child screens and overlays in
the 17 sections named `Files / ...`** on `Bertrand - WIP` in
[Arca NAS](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS).
The browser provided access despite the Figma MCP connector's call limit.
This supersedes the earlier partial Files review. The coverage table and linked
frame inventory below record what was inspected. `Reference / ...` sections and
the standalone Versions page are outside this particular review.

The UI observations are verified design references. The agreed table in the README
fixes its listed features, methods, routes and explicitly named inputs.
Additional field names, schemas and backend behavior in the expanded reference
below remain **Proposed** where not covered by that agreement. Methods mean
HTTP methods, not Python function names.

| Feature group | Operation supported by the reviewed design | Method | Route / input (see the README baseline) |
| --- | --- | --- | --- |
| Browsing and navigation | List accessible files in the selected folder | `GET` | `/api/files/?folder_id={id}`; omitting `folder_id` means the user's root. |
| Browsing and navigation | List child folders, including move destinations | `GET` | `/api/folders/?parent_id={id}`; omitted parent means the user's root. Only show authorized destinations. |
| Browsing and navigation | Read folder identity, parent, user-relative path and breadcrumbs | `GET` | `/api/folders/{id}/`. Return an ordered breadcrumb array containing folder IDs and names. |
| Browsing and navigation | Back, Forward and Refresh | Reuse `GET` | Re-fetch file/folder resources for the frontend's navigation state. The Refresh overlay is frontend loading feedback. |
| Search, filter and sort | Search file/folder names and order results | `GET` | Existing listing routes with proposed `q` and `ordering`. Choose one ordering value: `name`, `-name`, `modified_at` or `-modified_at`. |
| Search, filter and sort | Show unprotected files and red/yellow counts | `GET` | `/api/files/?protection=unprotected`, optionally with folder/search parameters. Include pending verification and missing/failed verification; return counts for the same authorized scope. |
| File details and protection | Populate the selected-file panel | `GET` | `/api/files/{id}/`; metadata, uploader, current version, SHA-256, redundant-copy/compression details and verification reason. |
| Upload | Submit each new file to the selected folder | `POST` | `/api/files/`; multipart `file` and destination `folder_id`. Proposed approach: one request per queued file, with per-file results. |
| Upload conflicts | Keep Both | `POST` | Reuse `/api/files/` with agreed `conflict_action=keep_both`. The server returns the actual collision-free name, e.g. `report_q3 (1).pdf`, and a distinct file ID. |
| Upload conflicts | Replace the identified existing file's current content | `PUT` | Agreed `/api/files/{id}/content/`; proposed multipart `file`, with a current-version precondition still to be defined. Keep the file identity and delegate revision handling to `versions`; do not discard history. The method/route were approved by the user on 2026-10-13. |
| Upload status | Show transfer progress, finished uploads and backup state | Browser progress plus `GET` | Browser byte-transfer events drive percentages; the upload response returns the file ID and recorded backup/verification state. Refresh `/api/files/{id}/` or the listing after acceptance. Uploaded does not mean protected. |
| Upload controls | Continue when the modal closes; Cancel Upload | Frontend controls; server cancellation semantics open | Keep the queue outside the modal lifecycle. Closing the modal does not abort requests. Cancel can stop unsent files and abort active requests; acceptance races, temporary cleanup and already accepted files need an explicit contract before adding a server cancellation endpoint. |
| Download | Download a current file | `GET` | `/api/files/{id}/download/`; original file bytes with a download filename. |
| Download | Download selected files as one ZIP | `POST` | `/api/files/download/`; proposed JSON `{ "file_ids": ["..."] }`. Authorize every file; return a ZIP attachment. Generation limits and failure semantics remain open. |
| Rename | Change a file's name | `PATCH` | `/api/files/{id}/`; JSON `{ "name": "dataset_2026_final.csv" }`. Return updated metadata. |
| Move | Change a file's destination folder | `PATCH` | `/api/files/{id}/`; JSON `{ "folder_id": "..." }`. Reuse folder reads for the destination chooser; return updated location metadata. |
| Delete | Delete the selected file after confirmation | `DELETE` | `/api/files/{id}/`; then refresh the listing/counts. What remains recoverable, how history/copies are handled and quota effects are undecided. |
| Folder creation | Create a real directory with the chosen name | `POST` | `/api/folders/`; JSON `name` and `parent_id`. Return the created folder ID for navigation, including an empty children result. |
| Version history | List current and historical versions | `GET` | `/api/files/{id}/versions/`; file identity/name, version count and an array of version IDs, numbers, logical file sizes and `is_current`. Owned by `versions`. |
| Version history | Download a selected historical version | `GET` | `/api/files/{id}/versions/{version_id}/download/`; reconstruct and verify the original version bytes, then return an attachment. Owned by `versions`. |
| Capacity and error dialogs | Explain a name conflict or insufficient allowance/space | Error responses from the operation | Proposed stable error `code`, human-readable `detail`, and typed data such as `required_bytes`, `remaining_bytes`, `used_bytes`, `limit_bytes` or an authorized `existing_file_id`. Reuse `GET /api/me/quota/` for the personal bar. |

**Data the reviewed screens need:** byte sizes and counts are JSON integers,
percentages/ratios are JSON numbers, IDs and labels are strings, timestamps are
ISO 8601 strings, flags are booleans, and repeated results are arrays of objects.
Use JSON `null` for unavailable data rather than returning a literal dash.
These are proposed response fields, not database model definitions.

| Response | Proposed data needed by the reviewed UI |
| --- | --- |
| File list | `results[]` containing `id`, `folder_id`, `name`, `extension`, `size_bytes`, `modified_at`, `protection_status`, `verification_status` and `reason_code`; counts for total accessible files in the chosen scope, matching files and returned items. The unprotected view also needs missing/failed-copy and pending-verification counts. |
| Folder list/details | Folder IDs/names, `parent_id`, relative path, `breadcrumbs[]`, and child counts. Empty folders return empty arrays and zero counts. Files and folders can be combined for display by the frontend without requiring a second virtual folder tree. |
| File detail | The list fields plus user-relative `location`, uploader identity/name, current version ID/number, the actual current file's full SHA-256, copy existence, whether compression was used, original/stored byte sizes, nullable compression algorithm/ratio, and verification/protection reason. The frontend may abbreviate checksums. |
| Upload result | Accepted file ID, actual saved name/location, current version and backup/verification state. Backup creation and pending verification are different stages; an accepted file is not protected until the redundant copy is verified recoverable. |
| Version list | `versions[]` with stable ID, numeric version number, `size_bytes`, `is_current` and creation timestamp; file name and version count. UI labels such as `03` are frontend formatting of an integer. The displayed size is the reconstructed file size, not stored delta size. |
| Quota | The existing proposed `quotas` response supplies personal used, limit and remaining bytes; exact accounting remains undecided. The fixed four-way allocation does not remove secondary/temporary capacity checks. |

The normal, filtered, renamed, moved, deleted and uploaded result screens all
reuse these resources. Checkboxes, select-all, selected counts, grid/list layout,
menus, modal controls, the drop target, removing an unsent queued item and
Refresh loading feedback are frontend interactions. They do not each need an
endpoint. No selected-file bulk rename, move or delete contract is established
by these designs. The ZIP selection dialog establishes a multi-file download,
not recursive folder download.

**Observed design versus existing core scope:** folder rename/move
(`PATCH /api/folders/{id}/`) and delete (`DELETE /api/folders/{id}/`) remain
proposals for the existing folder-management responsibility, but dedicated
folder mutation dialogs/results were not present in these 17 sections.
Historical restoration remains in the core `versions` responsibility and the
earlier API proposal, but the five reviewed history dialogs show listing and
downloads rather than a Restore action. Do not label those actions as newly
confirmed by this Files review.

**Decisions still needed for the API contract:**

- The conflict dialog offers Cancel, Keep Both and Replace. Keep Both creates
  a distinct file; Replace must integrate with scoped version history. Agree
  replacement preconditions, quota effects and failure behavior before wiring
  it. The user approved `PUT /api/files/{id}/content/` on 2026-10-13;
  the detailed replacement contract remains open.
- Every delete dialog contains “You can restore this file only once. Use it
  wisely.” Preserve the intentional design copy. Subsequent decisions approved
  recoverable deletion on 2026-10-21 and `POST /api/files/{id}/restore/` on
  2026-10-23. The one-recovery-per-lifetime rule is provisional pending team
  confirmation; development may proceed. The control's UI placement, retained
  history/redundant-copy handling and physical handling after a subsequent
  deletion remain open; no trash screen or purge/retention policy is approved.
- Define Cancel Upload effects for unsent, active and already accepted files.
  Closing the modal is separate from cancellation. The design does not promise
  resumable transfers or continuation after closing/reloading the browser tab.
- Define whether a primary upload is accepted but reported unprotected when
  secondary storage/verification fails, or the operation fails. Never report
  success as verified protection before verification completes.
- Agree search scope (current folder versus all accessible files). The keyword
  placeholder does not establish content indexing or tags. Pagination remains
  a proposal for bounded responses; no pagination control was observed.
- Confirm whether the `205 GB / 250 GB` STORAGE bar is personal quota. Its
  values suggest that interpretation, but the label alone does not establish
  it; do not hard-code the sample capacity. Whole-drive figures belong to
  `dashboard`, while personal quota belongs to `quotas`.
- Agree ZIP generation limits/failure handling, non-empty-folder deletion,
  and additional compression tuning. ZIP/folder behavior remains open.
  Zstandard was selected as the initial compressor on 2026-10-26; the
  keep-if-smaller rule was reconfirmed on 2026-10-31 as documented in [architecture](architecture.md).
  The later 2026-10-23 decision selects the latest complete file and reverse
  deltas for historical reconstruction; it does not settle these other choices.

All file, folder, version and ZIP reads/writes enforce ownership and permissions.
Validate names and destinations within configured user roots; keep actual
primary paths and database metadata consistent. Folder moves must not create
cycles. Recheck conflicts, quotas and capacity during writes rather than trusting
the frontend's displayed values. Proposed errors include `name_conflict`,
`quota_exceeded`, `primary_storage_full`, `secondary_storage_unavailable` and
`verification_failed`; an error's operation and storage stage matter.

Upload enters through `files`. `storage` owns selective compression: inspect
file characteristics, estimate/test compressibility, compare sizes, keep a
compressed redundant representation only when worthwhile under configurable
policy, otherwise keep an uncompressed copy, then verify recoverability.
`versions` owns compressed xdelta3 history and SHA-256-verified reconstruction;
it reuses compression primitives. The UI does not require a manual compression
endpoint. These responsibilities stay within the frozen six-app list.

The Files header/sidebar reuses proposed account identity
(`GET /api/auth/me/`), quota (`GET /api/me/quota/`) and system metrics
(`GET /api/dashboard/system/`). A system sample is not proof that every storage
component is healthy; define SYSTEM ONLINE accordingly. Whole-drive statistics,
when required, come from `GET /api/dashboard/`.

**Live review coverage — 2026-10-12:**

| Files section | Individually inspected frames |
| --- | ---: |
| Navigation – Back and Forward | 2 |
| Navigation – Refresh | 1 |
| Action menus | 13 |
| Delete | 5 |
| Delete results | 5 |
| Download | 11 |
| File details | 5 |
| Folder views | 4 |
| Main screens | 3 |
| Move | 5 |
| Move results | 5 |
| Other dialogs | 3 |
| Overlay assets | 13 |
| Rename | 6 |
| Rename results | 5 |
| Upload | 7 |
| Version history | 5 |
| **Total: 17 sections** | **98** |

<details>
<summary>All 98 reviewed frame names and Figma links</summary>

**Files / Navigation – Back and Forward (2)**

- [Files – Navigation – Returned from Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=199-1290) — `199:1290`
- [Files – Navigation – Returned from Research](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=199-1054) — `199:1054`

**Files / Navigation – Refresh (1)**

- [Files – Navigation – Refresh feedback (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=199-505) — `199:505`

**Files / Action menus (13)**

- [Files – Raw photos actions filtered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18702) — `188:18702`
- [Files – Raw photos actions (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12433) — `188:12433`
- [Files – Thesis actions filtered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18677) — `188:18677`
- [Files – Thesis actions (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12408) — `188:12408`
- [Files – Logs actions filtered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18652) — `188:18652`
- [Files – Logs actions (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12383) — `188:12383`
- [Files – Raw photos actions Archive (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-21058) — `188:21058`
- [Files – Drone actions filtered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18627) — `188:18627`
- [Files – Drone actions Research (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-21033) — `188:21033`
- [Files – Drone actions (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12358) — `188:12358`
- [Files – Dataset actions filtered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18602) — `188:18602`
- [Files – Dataset actions Research (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-21008) — `188:21008`
- [Files – Dataset actions (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12351) — `188:12351`

**Files / Delete (5)**

- [Files – Delete raw photos (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-15484) — `188:15484`
- [Files – Delete thesis (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-14660) — `188:14660`
- [Files – Delete logs (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-13836) — `188:13836`
- [Files – Delete drone (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-13012) — `188:13012`
- [Files – Delete dataset (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-2718) — `183:2718`

**Files / Delete results (5)**

- [Files – Dataset deleted](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-5352) — `183:5352`
- [Files – Drone deleted](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-16710) — `188:16710`
- [Files – Raw photos deleted](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-17427) — `188:17427`
- [Files – Thesis deleted](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-17188) — `188:17188`
- [Files – Logs deleted](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-16949) — `188:16949`

**Files / Download (11)**

- [Files – Download drone (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-9194) — `188:9194`
- [Files – Download logs (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-9479) — `188:9479`
- [Files – Download thesis version 03 (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-19295) — `188:19295`
- [Files – Download thesis version 02 (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-19579) — `188:19579`
- [Files – Download thesis version 01 (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-19863) — `188:19863`
- [Files – Download thesis (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-9764) — `188:9764`
- [Files – Download raw photos (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-10049) — `188:10049`
- [Files – Download dataset version 02 (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18727) — `188:18727`
- [Files – Download dataset version 01 (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-19011) — `188:19011`
- [Files – Download dataset (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-8909) — `188:8909`
- [Files – Download selection (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-3269) — `183:3269`

**Files / File details (5)**

- [Files – Thesis details](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-6362) — `188:6362`
- [Files – Dataset details](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-6109) — `188:6109`
- [Files – Logs details](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-8325) — `188:8325`
- [Files – Drone details](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-6621) — `188:6621`
- [Files – Raw photos details](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-7127) — `188:7127`

**Files / Folder views (4)**

- [Files – Untitled folder (empty)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-20157) — `188:20157`
- [Files – Folder created](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-4888) — `183:4888`
- [Files – Archive folder](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-4653) — `183:4653`
- [Files – Research folder](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-4421) — `183:4421`

**Files / Main screens (3)**

- [Files – Unprotected (red only)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=99-445) — `99:445`
- [Files – Unprotected (red + yellow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=99-1093) — `99:1093`
- [Files – Normal browsing (no selection)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=165-2) — `165:2`

**Files / Move (5)**

- [Files – Move drone (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12729) — `188:12729`
- [Files – Move logs (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-13553) — `188:13553`
- [Files – Move thesis (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-14377) — `188:14377`
- [Files – Move raw photos (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-15201) — `188:15201`
- [Files – Move dataset (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-2987) — `183:2987`

**Files / Move results (5)**

- [Files – Logs moved to Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-17900) — `188:17900`
- [Files – Drone moved to Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-17666) — `188:17666`
- [Files – Dataset moved to Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-5584) — `183:5584`
- [Files – Raw photos moved to Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18368) — `188:18368`
- [Files – Thesis moved to Archive](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-18134) — `188:18134`

**Files / Other dialogs (3)**

- [Files – New folder (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-2179) — `183:2179`
- [Files – Not enough space (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-3821) — `183:3821`
- [Files – Filename conflict (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-3552) — `183:3552`

**Files / Overlay assets (13)**

- [Files – New menu (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-1055) — `183:1055`
- [Files – Upload progress (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-811) — `179:811`
- [Files – Download selection (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-944) — `179:944`
- [Files – Rename dataset (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-882) — `179:882`
- [Files – Upload ready (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-482) — `179:482`
- [Files – Move dataset (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-915) — `179:915`
- [Files – Not enough space (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-990) — `179:990`
- [Files – New folder (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-866) — `179:866`
- [Files – Upload dragging (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-850) — `179:850`
- [Files – Upload empty (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-175) — `179:175`
- [Files – Filename conflict (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-974) — `179:974`
- [Files – Delete dataset (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=179-899) — `179:899`
- [Files – Row actions (overlay)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=168-45) — `168:45`

**Files / Rename (6)**

- [Files – Rename drone (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12458) — `188:12458`
- [Files – Rename logs (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-13282) — `188:13282`
- [Files – Rename thesis (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-14106) — `188:14106`
- [Files – Rename raw photos (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-14930) — `188:14930`
- [Files – Rename dataset entered (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-5837) — `188:5837`
- [Files – Rename dataset (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-2448) — `183:2448`

**Files / Rename results (5)**

- [Files – Dataset renamed](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-5120) — `183:5120`
- [Files – Raw photos renamed](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-16471) — `188:16471`
- [Files – Thesis renamed](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-16232) — `188:16232`
- [Files – Logs renamed](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-15993) — `188:15993`
- [Files – Drone renamed](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-15754) — `188:15754`

**Files / Upload (7)**

- [Files – Upload kept both](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-20692) — `188:20692`
- [Files – Uploaded files](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-20394) — `188:20394`
- [Files – Upload complete (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-4127) — `183:4127`
- [Files – Upload progress (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-1887) — `183:1887`
- [Files – Upload ready (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-1596) — `183:1596`
- [Files – Upload dragging (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-1327) — `183:1327`
- [Files – Upload empty (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=183-1057) — `183:1057`

**Files / Version history (5)**

- [Files – Logs version history (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-11759) — `188:11759`
- [Files – Raw photos version history (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-12043) — `188:12043`
- [Files – Drone version history (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-10619) — `188:10619`
- [Files – Thesis version history (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-11189) — `188:11189`
- [Files – Dataset version history (flow)](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS?node-id=188-10334) — `188:10334`

</details>
