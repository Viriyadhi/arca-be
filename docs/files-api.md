# Files API handoff

[Back to README](../README.md)

Implementation reference updated 2026-11-12 for folder management and API CSRF bootstrap. The README's agreed Files table
still defines scope. This guide describes the current backend, not a completed
frontend integration or deployment. Pending decisions are listed below.

Optional query parameter names, response shapes and error status choices below
describe the current implementation; they are not additional agreed product
features or separately ratified team API contracts.

## Authentication and frontend setup

All operations use the signed-in Django session; ownership comes from that
session. Never send an owner/user ID to choose whose storage to access.

- Send the session cookie with requests. A development proxy keeping `/api/`
  on the frontend's origin is the simplest starting point.
- Unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) also need the existing CSRF
  token in `X-CSRFToken`. CSRF protection remains enabled.
- Account session routes are now integrated: `POST /api/login/` accepts a
  username/password object or form and returns a success message;
  `POST /api/logout/` ends the session; `GET /api/me/` returns the signed-in
  user's ID, username and email. A successful login rotates the CSRF token, so
  subsequent unsafe requests must use the updated cookie value.
- Login itself requires CSRF protection. First call anonymous `GET /api/csrf/`: it
  returns `200 {"message": "CSRF cookie ready."}` and sets `csrftoken` without
  creating an authenticated session. Send that cookie and its value in
  `X-CSRFToken` to login; use the rotated cookie after login. The existing admin
  login page remains available.
- Anonymous account profile/logout requests return `403` under the current
  REST Framework session policy; anonymous Files requests return `401`.
- Cross-origin serving requires a separate origin/cookie/CSRF configuration
  decision. Do not assume CORS is configured.
- Send multipart data using `FormData`; let the browser set its `Content-Type`
  and boundary. Send JSON with `Content-Type: application/json`.

## Requests and success responses

Paths include the trailing slash. Root storage is represented by an omitted
listing folder ID or JSON `null` when moving a file or folder.

| Request | Input | Success |
| --- | --- | --- |
| `GET /api/files/` | Optional `folder_id`, `search`, `ordering`, `protection` query parameters | `200 {"files": [...]}` |
| `GET /api/folders/` | Optional positive integer `folder_id`; omit for root | `200 {"breadcrumbs": [...], "folders": [...], "files": [...]}` |
| `GET /api/folders/{id}/` | No body | `200 {"folder": {..., "breadcrumbs": [...]}}` |
| `POST /api/folders/` | JSON `{"name": "Documents", "parent_id": null}`; parent ID optional | `201 {"folder": {...}}` |
| `PATCH /api/folders/{id}/` | Exactly `{"name": "Renamed"}` OR `{"parent_id": 123}`; `null` moves to root | `200 {"folder": {..., "breadcrumbs": [...]}}` |
| `DELETE /api/folders/{id}/` | No body; recoverable subtree deletion | `204`, empty body |
| `POST /api/folders/{id}/restore/` | No body; deletion-group root ID | `200 {"folder": {..., "breadcrumbs": [...]}}` |
| `POST /api/files/` | Multipart: exactly one `file`; optional positive integer `folder_id`; optional `conflict_action=keep_both` | `201 {"file": {...}, "warning": null_or_text}` |
| `GET /api/files/{id}/` | No body | `200 {"file": {...}}`, including uploader, current version and protection |
| `PUT /api/files/{id}/content/` | Multipart: exactly one `file` containing the complete new content | `200 {"file": {...}, "warning": null_or_text}` |
| `PATCH /api/files/{id}/` | JSON `{"name": "renamed.txt"}` OR `{"folder_id": 123}`; use `null` for root | `200 {"file": {...}}` |
| `DELETE /api/files/{id}/` | No body | `204`, empty body |
| `POST /api/files/{id}/restore/` | No body | `200 {"file": {...}}` |
| `GET /api/files/{id}/download/` | No body | `200`, attachment stream |
| `POST /api/files/download/` | JSON `{"file_ids": [123], "folder_ids": [456]}`; either array optional, at least one selected item | `200`, ZIP attachment stream |
| `GET /api/files/{id}/versions/` | No body | `200 {"file": {...}, "version_count": n, "versions": [...]}` |
| `GET /api/files/{id}/versions/{version_id}/download/` | No body; version ID is the history row's `id`, not its version number | `200`, attachment stream |

Each multipart request handles one file. The frontend can submit multiple files
as separate requests. Omitting `folder_id` uploads to root. Filenames and folder
names are case-sensitive; Keep Both picks an available suffix such as `notes (1).txt`.
Deleted files do not block a new upload using the former name.

### Browse, search and sort

- Browse through `/api/folders/`: omit `folder_id` for root, or supply a folder
  ID for its breadcrumbs, immediate folders and active files together. It does not recurse.
- `/api/files/` remains available for file-specific listing, search, filtering
  and sorting. Without search, omitted `folder_id` lists root files; otherwise
  it lists that folder's immediate files.
- A nonblank `search` matches filenames case-insensitively across all of the
  current user's active files, regardless of the displayed folder. It does not
  search file contents or folder names.
- `ordering`: `name` (default), `-name`, `modified_at`, `-modified_at`.
  Modification sorting uses the file's `updated_at`; ties use its ID.
- `protection`: `all` (default) or `unprotected`. Pending, failed, missing,
  unavailable and stale-version backups count as unprotected.
- Combined browsing sorts folders and files by name. Use `/api/files/` for
  file-specific search, ordering and protection filtering.
- GET `/api/folders/` rejects legacy `parent_id` with `400` and an instruction
  to use `folder_id`, even if both are present. Folder creation JSON and folder
  metadata still use `parent_id`.

### Folders and paths

Root means the signed-in user's configured storage root, displayed as `/`.
Omitting `folder_id` from `/api/folders/` lists its immediate folders and files;
`parent_id: null` on a folder means it is directly inside that root. A folder
named `Arca Demo` is an ordinary folder and does not represent the root.

After running the updated local seeder, Documents contains both files and subfolders:

```text
Your storage root /
├── Arca Demo
├── Documents
│   ├── meeting-notes.txt
│   ├── project-notes.txt
│   ├── reading-list.txt
│   └── University
│       └── Semester One
│           └── Assignments
├── Examples
└── Reports
```

The seeder creates this folder structure, with three sample files directly in
Documents. University contains Semester One, which contains Assignments. Those
three nested folders start empty of files. Existing files are preserved on rerun.
Each new folder uses its containing folder's ID as `parent_id`; use `null` to
create it directly in the storage root.

File and folder objects include a user-relative display `path`, such as
`/Documents` or `/Documents/project-notes.txt`. These paths do not expose the
server's configured disk paths. Existing IDs remain the identifiers used in
requests.

When a user opens a folder, request `/api/folders/?folder_id={id}` once for
both its immediate subfolders and files. Frontends migrating from the former
`/api/folders/?parent_id={id}` plus `/api/files/?folder_id={id}` pair should
replace the two calls with this one call and rename the browsing query parameter
to `folder_id`. Keep `/api/files/` for file-specific search/filter/sort controls.
`/api/folders/{id}/` still returns metadata with nested `folder.breadcrumbs`,
excluding synthetic Home, and no contents. Its response is unchanged.

Combined browsing returns three top-level arrays:
`{"breadcrumbs": [...], "folders": [...], "files": [...]}`, with no `context`
envelope. An empty folder has empty `folders` and `files` arrays but retains its
breadcrumbs. File entries have the same fields as `/api/files/`, which continues
returning `{"files": [...]}`.
The request chooses the folder; each item's `path` shows where it belongs.

At root, `breadcrumbs` is exactly `[{"id": null, "name": "Home"}]`. In a
selected folder, Home comes first, followed by every existing ancestor and the
current folder once each, ordered from root to current. For Assignments in the
tree above, display `Home > Documents > University > Semester One > Assignments`.
Each entry contains only `id` and `name`. Use an entry's folder ID as `folder_id`
to navigate; for Home's `null` ID, omit `folder_id`. A display path such as
`/Documents/University` is readable metadata, not the navigation input.
A nonblank filename search on `/api/files/` still covers the owner's active
files across all folders, even when `folder_id` is supplied.
`GET /api/files/?protection=unprotected&all_folders=true` lists the signed-in
owner's active unprotected files across all folders. Omit `folder_id` in this
mode. An optional `search` narrows the results by name. Omitting
`all_folders` or using `false` preserves the existing behavior.

### Metadata

File list entries contain `id`, `name`, `folder_id`, `path`, `size_bytes`, `created_at`,
`updated_at`, and `protection`. Detail adds `sha256`,
`uploader: {id, username}`, and `current_version: {id, version_number, created_at}`.
Mutation responses contain the basic file metadata, including SHA-256; refetch
details or the listing for the resulting protection information.

The `protection` object contains:

```json
{
  "is_protected": true,
  "verification_status": "verified",
  "verified_at": "2026-11-05T00:00:00Z",
  "compression_algorithm": "zstd",
  "stored_size_bytes": 100,
  "saved_bytes": 900,
  "compression_ratio": 10.0
}
```

This is an illustrative shape, not live data. Raw copies have a `null`
compression algorithm. When unprotected, compression/savings fields are `null`.
An empty verified raw file has a `null` ratio to avoid division by zero.

The history response's `file` includes `id`, `name`, `folder_id` and `path`.
History entries contain `id`, `version_number`, `previous_version_id`,
`size_bytes`, `sha256`, `created_at`, and `is_current`, newest first. Historical
downloads use the file's current name. Internal storage paths are not returned.

## Upload, protection and failures

Uploading/replacing first saves primary content and its version metadata, then
synchronously attempts redundant-copy creation and verification. The response
waits for that attempt; there is no background job or progress endpoint.

A non-null `warning` with upload `201` or replacement `200` means the content
was saved but protection could not be confirmed. Show that warning and refresh
the listing; do not upload the same content again automatically. A missing or
stale backup is never counted as protecting the latest content.

Compression keeps Zstandard output only when strictly smaller than the
original. Raw and compressed copies are read back and checked against the
original SHA-256. GET metadata uses that recorded verification plus present
path/size checks; it does not rehash the entire backup for each listing.

| Status | Meaning / frontend action |
| --- | --- |
| `400` | Invalid fields, filename conflicts or a rejected restore; display the error. |
| `401` | No authenticated session. |
| `403` | CSRF rejection or an account without storage access. CSRF responses may be HTML. |
| `404` | Missing or inaccessible file/folder/version metadata; some mutation paths also use this for missing physical content. Other users' IDs do not grant access. |
| `405` | Wrong HTTP method. |
| `503` | Storage, database or reconstruction failure. Refetch state before retrying a mutation: a failed acknowledgement can leave the outcome uncertain. |
| `507` | Insufficient disk space detected while preparing/writing content, history, recovery or download workspace. |

View errors use either `{"error": "message"}` or `{"errors": [...]}`;
some validation errors instead use `{"errors": {"field": ["message"]}}`.
Check the status and response content type before parsing JSON. A successful
`204` and attachment streams are not JSON responses.

Disk checks use the actual destination filesystem, including occupied temporary
files. Compressed output is checked by output chunk, not by an arbitrary
compression-savings threshold. Delta generation uses the older target size as
an initial workspace estimate. Checks do not reserve space against concurrent
writes; actual I/O failures are still handled. Backup verification currently
needs temporary decompressed bytes on secondary storage, so allow working
space beyond the final compressed copy size.

## Downloads and recovery

Current, ZIP and historical downloads do not repair or recreate missing primary
content. Missing primary bytes or an unresolved replacement fail with HTTP
`503` without changing stored bytes or metadata. Current and ZIP downloads
also return `503` if the opened file's size differs from the saved size.

The core individual-file recovery service remains available internally. It
checks SHA-256 and size before publishing recovered bytes and never overwrites
an existing primary file. No automatic download trigger or additional recovery
endpoint has been approved. Missing folders/whole disks are not recreated.

Historical reconstruction then follows reverse deltas and verifies each step.
Missing/corrupt deltas fail the request; they are not replaced with guessed
content. The current full file stays on primary storage, and history is not a
set of full retained copies.

ZIPs accept `file_ids`, `folder_ids`, or both. Array entries must be positive
JSON integers, excluding booleans. At least one selection is required. Folder
selection recursively includes active owned descendants, preserves paths relative
to the user storage root, and includes empty directory entries. Repeated IDs and
overlapping selections produce one archive entry per item. Deleted content,
retained history, redundant copies and untracked filesystem files are excluded.
A missing selected source or descendant fails the whole download. Preparation
uses temporary disk space; no recovery runs on download.

Folder rename and move preserve the folder/file IDs, descendant relationships,
version and redundant-copy paths, and quota accounting. Rename and move cannot
be combined in one request. `parent_id: null` uses the normal move operation to
Home. Name conflicts, self/descendant moves and invalid names return `400`;
foreign or missing IDs and unavailable source/destination directories return
`404`. An unchanged name or parent succeeds without moving anything.

Folder deletion hides the active subtree and retains the contents, versions and
redundant copies. Restore the deletion-group root at its original parent/name;
restore succeeds for the whole group or leaves it deleted. Previously deleted
files or subfolders remain deleted and retain their separate recovery state.
Restore rejects unavailable parents and name conflicts; individual file restore
cannot bypass a folder deletion group or a hidden containing folder. A group
restore consumes the one successful restore allowance for each included file.
A folder can be deleted again. If any included file has already used its
allowance, restore returns HTTP 400 and the entire group stays deleted. This
limit is tracked per file, so a group with no files can be restored again.
IDs and retained quota usage remain unchanged. No trash screen, purge
endpoint, retention policy or historical rollback is added.

Deleted-file restore is separate from repairing missing current bytes. Restore
uses the original folder/name and rejects conflicts without changing retained
contents. The provisional one-successful-restore-per-lifetime rule is enforced.

## Verification and remaining integration

Run the isolated tests as described in [development](development.md#automated-tests).
They use temporary database/storage data and the real xdelta3 executable.
The MySQL-specific tests exercise simultaneous Keep Both uploads, replacements
and missing-file recoveries; SQLite skips those locking checks.

- [x] Agreed Files routes and core operations implemented.
- [x] Reverse-delta history, verified redundancy, protection details/filtering,
  disk checks and the core individual-file recovery service implemented.
- [x] Downloads leave missing primary files unchanged; automatic repair removed.
- [x] Repeatable lifecycle, failure, ownership, CSRF and concurrency tests added.
- [x] Existing account session routes integrated with Files, including login
  CSRF protection, input validation and cross-app session tests.
- [x] API CSRF-cookie bootstrap added; login still rotates the token.
- [ ] Frontend integration and browser cookie-flow verification.
- [x] Quota checks integrated into uploads and replacements. A missing quota
  returns `quota_not_configured`; exceeding it returns `quota_exceeded`.
- [x] Confirm logical full-version quota accounting (2026-11-25).
- [ ] Confirm the allocatable budget and verify the four intended users' quotas.
  See [local quota setup](DATABASE_SETUP.md#quota-setup).
- [ ] **Needs team confirmation:** one successful deleted-file recovery per
  file lifetime; development remains provisional.
- [ ] Cancel Upload effects on accepted files, ZIP limits and retained-data
  policies remain undecided. No new policy has been assumed.
- [ ] Shared staging/browser integration and public HTTPS deployment.
