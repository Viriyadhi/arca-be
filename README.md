# Arca Backend

## 1. Install the tools

Install these on Windows:

- [Python 3.14, 64-bit](https://www.python.org/downloads/windows/)
- [MySQL Community Server 8.4](https://dev.mysql.com/downloads/mysql/) — choose the Windows MSI installer.

Use MySQL Configurator to set a root password and configure a Windows service.
Keep port **3306**, and leave **Open Windows Firewall ports for network access** unchecked.
See the [official Windows installation guide](https://dev.mysql.com/doc/refman/8.4/en/windows-installation.html).

Use **PowerShell** for the commands below.

## 2. Git workflow

Work on your own branch, open pull requests into **develop**, and merge tested releases from **develop** into **main**.
Do not commit directly to either shared branch.

Use `feat/task-name` for features or `fix/task-name` for bug fixes.
Replace `feat/file-upload` below with your own branch name, and use the same name when pushing.

### First-time clone

Copy the HTTPS or SSH clone URL from GitHub's **Code** menu. The example uses HTTPS:

```powershell
git clone --branch main https://github.com/Viriyadhi/arca-be.git
cd arca-be
git checkout --track origin/develop
```

`checkout --track` creates a local `develop` linked to GitHub's branch.
Do not use `--single-branch` when cloning; the remote `develop` branch is needed too.
If already cloned, skip this step. Then choose the appropriate workflow below.

### Start a new task

Before working, check `git status --short`. Commit or temporarily stash unfinished work before switching branches.
Update `develop` first, then create your task branch from it:

```powershell
git checkout develop
git pull --ff-only origin develop
git checkout -b feat/file-upload
```

`pull --ff-only` updates without creating a merge commit and stops if histories diverge.

### Continue an existing task

With your current work safely committed or stashed, switch to your existing branch and bring in the latest `develop`:

```powershell
git checkout feat/file-upload
git fetch origin
git merge origin/develop
```

`fetch` downloads remote updates; `merge` incorporates them into your task branch without rewriting commits.
Do not create a new branch for the same task every session.
`git pull --ff-only origin feat/file-upload` before merging `origin/develop`.
If Git reports conflicts or divergent histories, resolve them before continuing; do not force-push to bypass them.

### Push your work

Before pushing, bring in the latest `develop` using the existing-task steps above, then test and commit your changes.
Push your task branch, not `develop` or `main`:

```powershell
git push origin feat/file-upload
```

Open a pull request with **develop** as the base branch.

## 3. Install Python packages

From the project folder:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`-m venv` creates the isolated Python environment; `-r` installs the listed dependencies.

## 4. Keep MySQL local

Open the MySQL configuration file as administrator, normally:
`C:\ProgramData\MySQL\MySQL Server 8.4\my.ini`.

Under its existing `[mysqld]` section, add or update:

```ini
bind-address=127.0.0.1
mysqlx-bind-address=127.0.0.1
```

Save, then restart your MySQL service through Windows **Services**.
If it is an existing shared installation, check with its users before restarting.

Check the listening addresses:

```powershell
Get-NetTCPConnection -State Listen -LocalPort 3306,33060
```

Both should show `127.0.0.1` under LocalAddress, not `0.0.0.0` or `::`.
Port 33060 may be absent if MySQL's X Protocol is disabled.

## 5. Create your database

Open MySQL using your root password:

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe" -u root -p
```

Adjust the path if you installed elsewhere.

At `mysql>`, replace the password placeholder and run:

```sql
CREATE DATABASE arca_dev CHARACTER SET utf8mb4;
CREATE USER 'arca_app'@'127.0.0.1' IDENTIFIED BY 'YOUR_LOCAL_PASSWORD';
GRANT ALL PRIVILEGES ON arca_dev.* TO 'arca_app'@'127.0.0.1';
exit;
```

This creates a Unicode database and an account that can manage its tables.
If either already exists, check it rather than deleting it.

Each developer uses their **own local database and password**, not another developer's.

## 6. Give Django your password

Back in PowerShell, enter the password you chose for `arca_app`:

```powershell
$dbPassword = Read-Host "MySQL password" -AsSecureString
$env:MYSQL_PASSWORD = [System.Net.NetworkCredential]::new("", $dbPassword).Password
```

`-AsSecureString` hides your input; `$env:MYSQL_PASSWORD` supplies it to Django.

Keep `os.environ["MYSQL_PASSWORD"]` in settings. Do not put your password in the code.

The defaults are database `arca_dev`, user `arca_app`, host `127.0.0.1`, port `3306`.
A `.env` file is not loaded automatically.

## 7. Create tables

The clone must include `accounts/migrations/0001_initial.py`.
If it is missing, ask the model author to generate and commit it first.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
```

`check` validates settings; `--plan` previews changes; `migrate` applies them to your local database.
Use the committed migrations. Do not run `makemigrations` just to set up your clone.

## 8. Create a local admin (optional)

If you want to use Django's admin page:

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

Follow the username, email, and password prompts. `createsuperuser` creates an application administrator
in your local database, not a MySQL account. Choose your own password; this login is not shared through Git.
You only need to do this once per local database.

## 9. Run Django

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

`runserver` starts the local development server.
Open [127.0.0.1:8000](http://127.0.0.1:8000/). Stop with **Ctrl+C**.
To manage users, open [127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/) and use your local admin login.

## Next time

Open PowerShell in the project folder, ensure MySQL is running, repeat Step 6, then run the server.
Follow the Git workflow in Section 2 before working.
After pulling updates, reinstall requirements if changed and apply any new migrations.

[Django docs](https://docs.djangoproject.com/en/6.1/) · [Migrations guide](https://docs.djangoproject.com/en/6.1/topics/migrations/)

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

## Arca infrastructure planning

Planning status: 2026-10-09. This section records the agreed target architecture,
proposals, and decisions; it is not a deployment guide or confirmation that the
complete system is implemented. Keep this section current when the agreed
infrastructure changes.

### Agreed overall architecture

| Component | Responsibility in the target design |
| --- | --- |
| Debian server | Hosts the Arca backend, private database, and storage processing. |
| React + Tailwind frontend | Provides the browser interface for authenticated file management, version history, and storage reporting. |
| Django backend | Enforces ownership, permissions, quotas, and capacity checks; manages files, redundancy, compression, verification, and restoration. |
| MySQL | Stores application accounts and file, folder, version, and protection metadata. File contents remain on storage. |
| Primary storage | Holds current original files in real directories and filenames matching the web tree within each user's configured storage root. |
| Secondary storage | Holds verified recoverable redundant representations and compressed xdelta3 version deltas. Redundant copies are compressed selectively when worthwhile. |
| User access | Public HTTPS access with application authentication and per-user permissions. The public entry point's location and route remain undecided. |
| Administration | Private SSH through Tailscale; MySQL remains private. NAS users do not require Linux/SSH accounts. |

The current deployment has four application users with equal fixed quotas:
each receives one quarter of the configured allocatable storage budget. The
budget, exact quota size, and byte-accounting basis have not yet been specified.
Quotas include current files, retained history, and deleted-but-retained files.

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
compression remains selective; selection method and savings thresholds are not
settled by choosing Zstandard. Compression level remains adjustable and should
be evaluated against storage savings and server resource use. A later algorithm
change is an option for evaluation, not a selected replacement or an automatic
migration; existing compressed data must remain readable. Limited secondary
capacity does not guarantee that current redundant copies and all retained
history fit. This is agreed design, not implemented and verified compression.

### Agreed version-delta layout — 2026-10-30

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

### Frozen Django app organisation — confirmed 2026-10-10

The current FYP scope uses exactly six custom Django apps: `accounts`,
`files`, `quotas`, `versions`, `storage`, and `dashboard`. The user requested
checking this list against the recorded core scope; every recorded core
application responsibility has a home in the mapping below. Adding another
custom app requires a deliberate scope revision. This freezes the app list and
responsibility boundaries, not unresolved algorithms, models, API contracts,
or deployment decisions. It does not authorize application-code changes.
Verified locally on 2026-10-10: only `accounts` and `files` exist and are
registered among the custom apps; the other four have not been created.

Clarified 2026-10-09: the user wants to start by reviewing the dashboard design
and proposed API support in table form. This is design review only; the earlier
request did not authorize app scaffolding or implementation. No dashboard app
was created in this discussion.

| Frozen custom app | Responsibility within current scope |
| --- | --- |
| `accounts` | Application users, login/logout, current-user information, and account administration for the fixed four-user deployment. |
| `files` | File/folder metadata and ownership; browsing, search, filtering, upload/download, rename, move, and delete; keep primary files/directories and metadata consistent. |
| `quotas` | Four equal fixed limits, usage and remaining allowance, and enforcement shared by storage-changing operations. Include current files, retained versions, and deleted-but-retained files; accounting basis remains undecided. |
| `versions` | Linear version metadata, xdelta3 delta generation/application, lossless compression after delta generation, decompression before application, historical download/reconstruction/restoration, and SHA-256 validation of actual reconstructed file bytes. Reuse compression primitives. Latest complete primary file plus reverse deltas agreed 2026-10-23; Zstandard initially selected 2026-10-26 for post-delta compression; historical restoration semantics remain undecided. |
| `storage` | Configured primary/secondary paths and capacity checks, including processing space; selective-compression decision logic (inspect characteristics, estimate/test compressibility, compare sizes, and retain compressed or uncompressed copies according to configurable policy); reusable lossless compression/decompression functions; redundant-copy creation and metadata, protection/verification state, SHA-256 integrity checks, and current-file recovery. Zstandard initially selected 2026-10-26; selection method and thresholds remain undecided. |
| `dashboard` | Whole-NAS storage/protection/compression statistics, integrity summaries, root greeting/status message, two main protection layouts, and authorized unprotected-file preview. Personal quota comes from `quotas` separately. The separate proposed CPU/RAM/uptime endpoint belongs here; field names, metrics collection, caching, and refresh intervals remain proposed. |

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
Upload replacement and deletion semantics, quota byte accounting, selective
compression policy/thresholds, authentication mechanism, exact
API contracts, and public ingress/deployment remain unresolved; freezing the
app list does not select them or add stretch features.

`config` remains the Django project configuration and URL-routing package.
Existing `django.contrib` apps supply framework facilities. MySQL and xdelta3
are supporting software, not Django apps. Notifications, public registration,
and disk-administration apps are not required by the agreed current scope.

### API mapping from the Dashboard and Files designs — status by area

Dashboard references were reviewed on 2026-10-09; the complete Files-section
review below was performed live on 2026-10-12. On 2026-10-13 the user agreed
the Files development baseline below. Other areas and details not explicitly
approved remain proposals; agreement is not implementation verification.
 Verified 2026-10-12: the local
`config/urls.py` still routes only Django admin. The Files review includes upload
dialogs and per-file version-history/download dialogs. The standalone Versions
page and account dialogs remain outside that review's scope.

| Area | Routes (Files baseline agreed; other routes proposed) | Purpose |
| --- | --- | --- |
| Accounts | `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/me/` | Authenticate and supply the account name shown in the header. Public signup is not required for the four-user deployment. Authentication mechanism remains to be agreed. |
| Personal quota | `GET /api/me/quota/` | Return the equal fixed limit, used and remaining bytes, and current/history/deleted-retained usage breakdown. The exact accounting basis is still undecided. |
| Dashboard | `GET /api/dashboard/` | Return whole-NAS protection coverage, compression savings, primary/secondary capacity, and integrity-check summary. Personal quota is shown separately. Any unprotected-file preview remains restricted to files the requester may access. |
| Browsing | `GET /api/files/`, `GET /api/folders/`, `GET /api/folders/{id}/` | List/search authorized files and folders; supply folder children and breadcrumb metadata. Propose protection filtering, ordering by name/modified time, pagination, and counts needed for “5 of 128 files”. |
| File details | `GET /api/files/{id}/` | Supply the detail panel: name/type, user-relative location, byte size, modification time, uploader, current version, checksum, redundant-copy information, compression information, and verification/protection state. |
| File/folder changes | `POST`, `PATCH`, `DELETE`, and content `PUT` (Files baseline agreed) | Upload files or create folders; rename or move using metadata fields; replace identified file content through versioning; delete with semantics still to be agreed. Keep primary filesystem and metadata consistent and restrict destinations to authorized storage roots. |
| Downloads | `GET /api/files/{id}/download/`, `POST /api/files/download/` (agreed) | Download an authorized current file, or selected files as one ZIP. Updated 2026-10-12 from the live Download selection dialog; exact bulk request/response and archive-generation contracts remain proposed. |
| Version history | `GET /api/files/{id}/versions/`, `GET /api/files/{id}/versions/{version_id}/download/`, `POST /api/files/{id}/versions/{version_id}/restore/` (restore route remains proposed) | List history and obtain or restore a verified reconstructed version. Restore effects on current content/history remain undecided. Latest complete file plus reverse deltas agreed 2026-10-23; this does not approve the historical restore route. |

#### Files development reference — agreed 2026-10-13

**Agreed development baseline:** the user approved the following feature,
method and route grouping as the final Files scope for now. Use it until
the user approves a revision; future design changes do not silently expand
this baseline. The original visual review and its frame links are retained
below. This approval does not authorize application-code changes.

| Feature | Operation | Method | Agreed endpoint / input |
| --- | --- | --- | --- |
| Browsing | List files in a folder | `GET` | `/api/files/?folder_id={id}` |
| Browsing | List folders and move destinations | `GET` | `/api/folders/?parent_id={id}` |
| Navigation | Folder information and breadcrumbs | `GET` | `/api/folders/{id}/` |
| Search/filter/sort | Search names, filter unprotected files, sort results | `GET` | Existing listing endpoints with query parameters |
| File details | Metadata, uploader, version, SHA-256, compression and protection status | `GET` | `/api/files/{id}/` |
| Upload | Upload a new file | `POST` | `/api/files/` |
| Upload conflicts | Keep Both, using an available suffixed name | `POST` | `/api/files/` with `conflict_action=keep_both` |
| Upload conflicts | Replace current content while preserving version history | `PUT` | `/api/files/{id}/content/` |
| Download | Download the current file | `GET` | `/api/files/{id}/download/` |
| Download | Download selected files as one ZIP | `POST` | `/api/files/download/` with a `file_ids` array |
| Rename | Change the filename | `PATCH` | `/api/files/{id}/` with `name` |
| Move | Change the destination folder | `PATCH` | `/api/files/{id}/` with `folder_id` |
| Delete | Delete the selected file | `DELETE` | `/api/files/{id}/` |
| Deleted-file recovery | Recover a deleted file; approved 2026-10-23 | `POST` | `/api/files/{id}/restore/` |
| Folder creation | Create a named folder | `POST` | `/api/folders/` |
| Version history | List current and historical versions | `GET` | `/api/files/{id}/versions/` |
| Version history | Download a selected historical version | `GET` | `/api/files/{id}/versions/{version_id}/download/` |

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

##### Design review and supporting implementation proposals — reviewed 2026-10-12

Completed a live visual review of all **98 direct-child screens and overlays in
the 17 sections named `Files / ...`** on `Bertrand - WIP` in
[Arca NAS](https://www.figma.com/design/p9VjzB4P0mzoPm280nsFvP/Arca-NAS).
The browser provided access despite the Figma MCP connector's call limit.
This supersedes the earlier partial Files review. The coverage table and linked
frame inventory below record what was inspected. `Reference / ...` sections and
the standalone Versions page are outside this particular review.

The UI observations are verified design references. The agreed table above
now fixes its listed features, methods, routes and explicitly named inputs.
Additional field names, schemas and backend behavior in the expanded reference
below remain **Proposed** where not covered by that agreement. Methods mean
HTTP methods, not Python function names.

| Feature group | Operation supported by the reviewed design | Method | Route / input (see agreed baseline above) |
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
  and selective compression thresholds. These remain open. Zstandard was
  subsequently selected as the initial compressor on 2026-10-26.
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

#### Dashboard-focused proposal from the supplied references

The proposed `GET /api/dashboard/` is a read-only summary for whole-NAS figures.
The sections below describe the proposed response data, not separate Django apps
or a requirement for an endpoint per card. Routes and response fields remain
proposals; personal quota and account identity belong to their respective apps.

Agreed separation, 2026-10-09: keep system metrics separate from the main
dashboard response. The finalized proposal uses independent authenticated
`GET /api/dashboard/` and `GET /api/dashboard/system/` responses; omit `system`
from the main response. React fetches both when the page opens, then refreshes
them independently. Both routes can remain in the proposed `dashboard` Django
app. The route names, response schema, collection/cache implementation, and
refresh intervals remain proposed; the split is agreed, not implemented.

| Proposed endpoint | Responsibility | Proposed refresh while visible |
| --- | --- | --- |
| `GET /api/dashboard/` | Greeting/state, protection, compression, drive usage, integrity summary, and authorized unprotected preview. | On entry, after relevant file operations, and about every 15 seconds. |
| `GET /api/dashboard/system/` | Cached CPU, RAM, uptime, and sample timestamp. | On entry and about every 2 seconds. |

| Dashboard feature | Proposed API support |
| --- | --- |
| Protection | Protection percentage, total current original bytes, verified protected bytes, and unprotected bytes. Pending verification does not count as protected. |
| Storage savings / Compression | Original protected bytes, corresponding redundant-copy bytes, compression ratio, and bytes saved. Version-history occupancy is accounted for separately from current-copy compression savings. |
| Primary storage | Whole-drive total, used, and available bytes, plus utilisation percentage. |
| Secondary storage | Whole-drive total, used, and available bytes, utilisation percentage, and full/unavailable state. |
| Integrity summary | Last check time, check result, and error count. Zero verification errors does not mean every file has a verified copy. |
| Unprotected warning and preview | Whole-NAS unprotected-byte total; an access-restricted file preview with ID, name, type, size, and reason. Link to the proposed file-list API with a protection filter. |
| System panel and footer | Separate proposed `GET /api/dashboard/system/`: CPU usage, RAM used/total, uptime, and sampling time. Use one uptime source for both panel and footer. Access/sampling details remain undecided. |
| Personal quota, shown separately | Proposed `GET /api/me/quota/`: the logged-in user's equal fixed limit, used/remaining allowance, and current/history/deleted-retained usage breakdown. |
| Header account name and greeting | Proposed `GET /api/auth/me/` supplies account display information. The dashboard response includes a root-level `message` for the greeting/status sentence, using the authenticated user's name. |

#### Dashboard layouts and greeting — clarified 2026-10-09

The supplied references have two main protection layouts. They use the same
response structure; the UI shows or hides the warning and unprotected preview.
The user requested the greeting/status sentence as a root-level `message`,
beside `scope` and `generated_at`. These are confirmed design requirements,
not implemented behavior. The `state` field and enum names below are proposed.

| Reference layout | Proposed `state` | Condition | Example `message` |
| --- | --- | --- | --- |
| State A | `"all_protected"` | Current files exist and every current file has a verified recoverable redundant copy. | `"Good morning, Seann. All files are protected."` |
| State B | `"needs_attention"` | At least one current file lacks a verified recoverable redundant copy, including verification pending/failed. | `"Good morning, Seann. 170 GB needs attention."` |

Derive the layout from current-file protection records and known file counts,
not a rounded percentage: a percentage displayed as 100% can hide a small
unprotected file, and zero-byte files also need a protection state. If data is
unavailable or there are no files, propose `state: null` with an explicit
unavailable/no-files message; do not claim that every file is protected.
The state describes protection, not general server health. A full secondary
drive alone does not change State A when all current files remain protected.

`message` is display text; React uses `state` for layout logic instead of parsing
the sentence. Greeting time zone, wording, and byte-unit formatting remain to be
agreed. The response is personalized because of the greeting and authorized
preview; do not share a completed response between users through a global cache.

#### Proposed dashboard response types

Technical draft, 2026-10-09; not an agreed or implemented contract.
`GET /api/dashboard/` returns an authenticated, read-only `application/json`
object for whole-NAS aggregates. Personal quota and account identity remain
separate API resources. Authentication mechanism/error responses remain undecided.

Use the following contract-level types (not Django model field declarations):

- `integer`: a JSON number without a fractional part. Byte sizes/counts are
  non-negative; integers in this browser-facing contract stay within the exact
  JavaScript safe-integer range. `compression.saved_bytes` is a signed difference.
- `number`: a finite JSON number; percentages use 0..100 and ratios use a multiplier.
- `Timestamp`: an RFC 3339 string in UTC with `Z`, for example
  `2026-10-09T00:00:00Z`. React converts it for local display.
- `T?`: `T` or JSON `null`. Keep the named key present; null means unavailable,
  unknown, or not yet measured, as described below. Known zero remains numeric 0.

The root contains `scope`, `generated_at`, `message`, `state`, `protection`,
`compression`, `storage`, `integrity`, and `unprotected`. System metrics are
returned separately by `GET /api/dashboard/system/`. The statistics sections are objects;
the dotted names below describe nesting. In `storage.*`, `*` means `primary` or `secondary`.

| Section | Proposed field(s) | Type | Meaning / units |
| --- | --- | --- | --- |
| Response metadata | `scope` | string literal `"nas"` | Aggregate scope; not a client-selected user ID. |
| Response metadata | `generated_at` | Timestamp | Time the response was assembled, not proof that every source was sampled at that instant. |
| Greeting/status | `message` | string | Complete display sentence for the authenticated user, based on the protection state. |
| Protection layout | `state` | string enum? | Proposed `"all_protected"` or `"needs_attention"`; null for unknown data or no files. |
| Protection | `protection.total_bytes`, `protected_bytes`, `unprotected_bytes` | integer? each | Bytes of current original files across the NAS; protected means a verified recoverable current copy exists. |
| Protection | `protection.percentage` | number? | `100 * protected_bytes / total_bytes`; range 0..100. |
| Compression | `compression.original_bytes`, `redundant_bytes` | integer? each | Original and stored redundant-representation bytes for the same verified current-file set. |
| Compression | `compression.saved_bytes` | integer? | Signed difference: original bytes minus corresponding redundant bytes. |
| Compression | `compression.ratio` | number? | Original bytes divided by corresponding redundant bytes; e.g. 2.10 means 2.10x. |
| Primary / secondary storage | `storage.*.total_bytes`, `used_bytes`, `available_bytes` | integer? each | Filesystem capacity, allocated usage, and space available to the application's service account. Includes occupancy outside current file copies, such as retained history. |
| Primary / secondary storage | `storage.*.used_percent` | number? | `100 * used_bytes / total_bytes`; range 0..100. |
| Primary / secondary storage | `storage.*.state` | string enum | `"available"`, `"full"`, or `"unavailable"`. Proposed full state means available bytes are zero; an operation can require more space even while this is available. |
| Integrity | `integrity.last_completed_at` | Timestamp? | Most recent completed whole-NAS current-copy integrity check; null if never run or its result is unavailable. |
| Integrity | `integrity.last_result` | string enum? | `"passed"` or `"failed"` for that completed check; null if no known result. |
| Integrity | `integrity.error_count` | integer? | Errors in that same check; null if no known result, 0 only for a known zero-error result. |
| Unprotected warning | `protection.unprotected_bytes` | integer? | Reuse the protection aggregate for the banner; do not maintain a duplicate byte total. |
| Unprotected preview | `unprotected.global_file_count` | integer? | Whole-NAS number of unprotected current files, including pending verification. |
| Unprotected preview | `unprotected.accessible_file_count` | integer? | Number the requester may access; may be larger than the limited preview list. |
| Unprotected preview | `unprotected.preview` | array of objects? | Limited authorized file preview; [] means known empty, null means unavailable. |

Each `unprotected.preview[]` object would contain:

| Field | Type | Constraint / purpose |
| --- | --- | --- |
| `id` | string | Opaque public file identifier; does not settle the future model's primary-key type. |
| `name` | string | Original filename, not an absolute server path. |
| `extension` | string? | E.g. `"csv"`, `"zip"`, or `"txt"`; null for a file with no extension. React maps it to a label/icon. |
| `size_bytes` | integer | Current original-file size in bytes. |
| `copy_exists` | boolean | Whether a current redundant representation is stored; this alone does not establish protection. |
| `verification_status` | string enum | `"not_verified"`, `"pending"`, or `"failed"` for this unprotected preview. |
| `reason_code` | string enum | Proposed `"secondary_storage_full"`, `"copy_missing"`, `"verification_pending"`, or `"verification_failed"`. React supplies user-facing wording. |

Calculation and availability rules:

1. For known counts, `total_bytes = protected_bytes + unprotected_bytes`.
   Pending/unverified/failed current copies remain in the unprotected total.
2. If total original bytes are known to be zero, all protection byte counts are
   0 and `percentage` is null (not 100). Determine whether there are no files from
   metadata file counts, not byte totals alone: zero-byte files can exist.
3. If corresponding redundant bytes are zero, `ratio` is null. When the verified
   set is known empty, compression byte totals and saved bytes are 0.
4. Compression metrics exclude historical deltas and use the same verified set
   as protection. Secondary-drive occupancy includes other retained/operational
   data, so do not calculate copy compression from total secondary used space.
5. `available_bytes` reflects service-account availability; filesystem reservation
   can make it differ from `total_bytes - used_bytes`. Validate configured storage
   targets before reporting them; an unavailable target returns null measurements
   with state unavailable rather than reporting another filesystem as that drive.
6. Unavailable protection/compression/count measurements return null, not invented
   zero/100 values. Report section values from consistent source sets and make
   cached timestamps explicit. Never serialize NaN or Infinity.
7. Preview entries follow ownership/permissions even though aggregates are global.
   A stored copy pending verification can be `copy_exists: true` while unprotected.
8. Return raw bytes/seconds and finite numeric percentages/ratios; React formats
   GB/GiB, percent signs, multipliers, relative times, and uptime strings.

Encoding references: [JSON / RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html)
and [timestamps / RFC 3339](https://www.rfc-editor.org/rfc/rfc3339.html).
These standards support the encoding choices; the Arca schema above is a proposal.

#### Proposed system metrics response types

Authenticated, read-only `GET /api/dashboard/system/` returns a separate
`application/json` object with `scope: "nas"`, `generated_at`, and a `system`
object. It uses the same Timestamp, integer, number, and nullable conventions
defined above. `generated_at` is response assembly time; `system.sampled_at`
is collection time and may be earlier because the response reads a cached sample.
The main dashboard response no longer contains a `system` object in this proposal.

| Section | Proposed field(s) | Type | Meaning / units |
| --- | --- | --- | --- |
| System metrics | `system.cpu_percent` | number? | Aggregate CPU utilisation, normalized to 0..100. Sampling interval/source remains undecided. |
| System metrics | `system.ram_used_bytes`, `ram_total_bytes` | integer? each | OS memory figures in bytes; used-memory measurement policy remains undecided. |
| System metrics | `system.uptime_seconds` | integer? | Server OS uptime in seconds; use the same field in the System panel and footer. |
| System metrics | `system.sampled_at` | Timestamp? | Time those system metrics were sampled; null when no known sample is available. |

#### System collection and refresh — proposed, 2026-10-09

Read metrics on the Debian NAS server, not in the browser or from the Django
process alone. A proposed Python dependency is `psutil`; it is not currently
listed in the inspected backend requirements. No dependency or collector was
installed by this design discussion.

| Metric | Proposed source | Response value |
| --- | --- | --- |
| CPU | `psutil.cpu_percent(interval=None)` in a stable sampler, with successive samples about 2 seconds apart. Ignore the first meaningless reading and return null until a valid sample exists. | `system.cpu_percent`: aggregate number, 0..100. |
| RAM | `psutil.virtual_memory()`: use `total` and propose `total - available` as the displayed used-memory policy. This policy remains to be agreed. | `system.ram_total_bytes` and `system.ram_used_bytes`: integer bytes. |
| Uptime | Elapsed seconds since server boot, e.g. `int(time.time() - psutil.boot_time())`. | `system.uptime_seconds`: integer seconds shared by panel/footer. |

CPU percentage needs two observations. Do not use a blocking
`cpu_percent(interval=1)` inside an HTTP request: it occupies the request worker
for the sampling interval. A stable sampler avoids inconsistent per-thread or
per-worker baselines. Collector placement and cache backend remain undecided;
multiple Django workers need access to the same snapshot if sampling once for
the whole service. Django's local-memory cache is per process, not shared.

Proposed refresh arrangement:

1. Collect a small system snapshot about every 2000 ms and retain `sampled_at`.
2. Fetch the system snapshot independently through authenticated
   `GET /api/dashboard/system/`, on page entry and about every 2000 ms while
   visible. Omit system metrics from the main `GET /api/dashboard/` response.
3. Refresh the full dashboard on entry, after relevant file operations, and about
   every 15 seconds while visible. Read recorded protection/integrity summaries;
   do not hash, decompress, reconstruct files, or scan the storage tree during
   dashboard polling. Cache reusable global aggregates/system snapshots while
   applying user identity and preview permissions to each final response.
4. Wait for each fetch to complete before scheduling the next; pause when the
   tab is hidden or the dashboard unmounts, and slow retries after errors.
   React can advance displayed uptime between successful server samples.

Separate routes avoid repeating storage/protection queries on every system
refresh. Both still share the Django server and request workers unless a
separate deployment is configured; the split alone does not isolate resource
usage. Keep the system handler small and non-blocking, and read cached
snapshots. Neither endpoint should start an integrity scan on a read.

With four visible tabs, a 500 ms interval produces about 8 requests/second
(480/minute), versus 2 requests/second (120/minute) at 2000 ms, excluding other
API traffic. More tabs add requests. The latter is a reasonable starting target
for a small cached response, not a verified capacity guarantee; measure actual
response latency and server load before finalizing the interval.

Technical references: [psutil system metrics](https://psutil.io/api/),
[Django caching](https://docs.djangoproject.com/en/6.1/topics/cache/),
[MDN polling without overlapping requests](https://developer.mozilla.org/en-US/docs/Web/API/Window/setInterval#ensure_that_execution_duration_is_shorter_than_interval_frequency),
and [MDN page visibility](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API).
These sources explain the mechanisms; the Arca endpoints, RAM policy, sampler,
cache setup, and refresh intervals above remain proposals.

#### Final proposed dashboard JSON example — 2026-10-09

Illustrative response for `GET /api/dashboard/`, based on the supplied mockups;
these are synthetic values, not live measurements or an implemented endpoint.
The response is an object containing an array at `unprotected.preview`.
Protection/storage figures follow the mockup's attention state. Compression uses
450 GB of verified current copies within 500 GB of total secondary occupancy;
the remaining occupancy can include history, unverified copies, and other data.
Whole-NAS counts and the requester's accessible preview deliberately differ.
These sample capacities do not choose actual device paths or quota amounts.

```json
{
  "scope": "nas",
  "generated_at": "2026-10-09T00:00:00Z",
  "message": "Good morning, Seann. 170 GB needs attention.",
  "state": "needs_attention",
  "protection": {
    "total_bytes": 820000000000,
    "protected_bytes": 650000000000,
    "unprotected_bytes": 170000000000,
    "percentage": 79.27
  },
  "compression": {
    "original_bytes": 650000000000,
    "redundant_bytes": 450000000000,
    "saved_bytes": 200000000000,
    "ratio": 1.44
  },
  "storage": {
    "primary": {
      "total_bytes": 1000000000000,
      "used_bytes": 820000000000,
      "available_bytes": 180000000000,
      "used_percent": 82.0,
      "state": "available"
    },
    "secondary": {
      "total_bytes": 500000000000,
      "used_bytes": 500000000000,
      "available_bytes": 0,
      "used_percent": 100.0,
      "state": "full"
    }
  },
  "integrity": {
    "last_completed_at": "2026-10-08T22:00:00Z",
    "last_result": "passed",
    "error_count": 0
  },
  "unprotected": {
    "global_file_count": 8,
    "accessible_file_count": 3,
    "preview": [
      {
        "id": "file_123",
        "name": "dataset_2026.csv",
        "extension": "csv",
        "size_bytes": 48200000000,
        "copy_exists": false,
        "verification_status": "not_verified",
        "reason_code": "secondary_storage_full"
      },
      {
        "id": "file_124",
        "name": "raw_photos.zip",
        "extension": "zip",
        "size_bytes": 37500000000,
        "copy_exists": false,
        "verification_status": "not_verified",
        "reason_code": "secondary_storage_full"
      },
      {
        "id": "file_125",
        "name": "thesis_draft.pdf",
        "extension": "pdf",
        "size_bytes": 120000000,
        "copy_exists": true,
        "verification_status": "pending",
        "reason_code": "verification_pending"
      }
    ]
  }
}
```

State A uses the same response structure. Set `state` to `"all_protected"`,
use `message: "Good morning, Seann. All files are protected."`, and return zero
unprotected bytes/counts with `unprotected.preview: []`. For a nonzero original
byte total, protected bytes equal total bytes and `percentage` is 100. Storage,
compression, and integrity fields still report their actual values rather than
fixed State A defaults. Empty/unknown-data rules remain as defined above.

#### Final proposed separate system JSON example — 2026-10-09

Illustrative response for `GET /api/dashboard/system/`; synthetic values only.
React updates the System panel/footer from this response independently of the
storage/protection cards. Both endpoints are required on initial dashboard load.

```json
{
  "scope": "nas",
  "generated_at": "2026-10-09T00:00:00Z",
  "system": {
    "cpu_percent": 14.0,
    "ram_used_bytes": 3800000000,
    "ram_total_bytes": 32000000000,
    "uptime_seconds": 1036800,
    "sampled_at": "2026-10-09T00:00:00Z"
  }
}
```

Personal quota remains a separate `GET /api/me/quota/` resource, and account
identity remains `GET /api/auth/me/`. Null/unavailable cases follow the typed
proposal above. Percentages and ratios in these examples are rounded to two decimal
places; display precision remains a proposed presentation choice.

Suggested file-list parameters are `folder_id`, `q`, `protection`, `ordering`,
and `page`. Initially, search would match file/folder names; the “keywords”
placeholder does not establish content indexing or a tagging feature.
The Unprotected filter includes both missing/unverified copies and pending
verification. List counts and summaries must describe the same authorized
search/filter population; empty folders need an explicit empty result. The
whole-NAS unprotected-byte total and an access-restricted file-list count are
different scopes and must be labelled accordingly.

Proposed representation of the red/yellow/green states:

| UI state | Redundant copy | Verification | Protected? |
| --- | --- | --- | --- |
| Red: no recoverable verified copy | Missing or failed/corrupt | Not verified or failed | No |
| Yellow: verification pending | Stored, compressed or uncompressed | Pending | No |
| Green: protected | Stored and recoverable | Passed for current file bytes | Yes |

Keep `copy_exists`, `verification_status`, `is_protected`, and `reason_code`
separate. Suggested reason codes include `secondary_storage_full`,
`verification_pending`, `verification_failed`, and `copy_missing`; React
maps them to wording and colours. The checksum shown must identify the actual
current file version. Return its full SHA-256 value and let React abbreviate it.
Expose paths relative to the user's configured root, not absolute server paths.
Replacing file bytes must not leave an older copy's protection result attached
to the new current version.

Dashboard quantities should be supplied in bytes, with percentages/ratios
calculated consistently for the same authorized data set:

- Protection is verified protected original bytes divided by total current
  original bytes. Pending verification does not count as protected. Define the
  no-files state explicitly rather than dividing by zero.
- Compression ratio and savings compare original bytes and redundant bytes
  for the same verified set. Secondary-drive occupancy also includes version
  deltas and retained data, so it is not automatically the compression denominator.
- Distinguish whole-drive capacity/usage from the logged-in user's quota.
  A Files bar labelled simply “820 GB / 1000 GB” cannot establish personal
  quota usage when the total budget is split equally among four users.
- The mockups show different uptime values in the sidebar and System panel.
  Return a consistent uptime in seconds and a metrics timestamp; React formats
  the display. CPU and RAM reporting is proposed read-only data, with access
  policy and sampling method still to be agreed.
- A last integrity check with zero errors does not imply complete protection;
  missing copies and failed checks are different conditions.

Propose stable operation error codes for `name_conflict`, `quota_exceeded`,
`primary_storage_full`, and unavailable/corrupt recovery data. The “File already
exists” dialog must not trigger a silent overwrite; replacement/version-creation
behaviour needs agreement. Upload transfer progress and redundant-copy
verification progress are separate: the browser can finish sending a file while
its redundant representation remains pending verification. Existing detail and
dashboard reads can report those states; a notification service, WebSockets, or
a particular background-job system is not established by these mockups.

Decisions still needed: access to CPU/RAM metrics and detailed system data; exact
quota accounting; collision/replacement, deletion, move and bulk-action behaviour;
Versions-page behaviour; and whether the bell represents any required notification
feature. Allowing uploads when secondary storage is full versus requiring verified
protection before success also remains an explicit product decision.

### Agreed requirements and documentation workflow

- Users must be able to access Arca's planned web interface, including upload
  and file management, through the public internet over HTTPS.
- SSH and MySQL remain private. HTTPS must be accompanied by application
  authentication and per-user file permissions.
- Record infrastructure proposals here as **Proposed**; mark a decision **Agreed** only
  after user approval. Mark configuration **Implemented and verified** only
  after applying it and checking the actual result. Do not record secrets.
- No ingress method, DNS provider, domain, proxy, or certificate setup has
  been selected. This planning work has made no live networking changes.

### Evidence and unresolved checks

The supplied router screenshot shows a private WAN IPv4 address in the
`10.0.0.0/8` range. This establishes upstream NAT, but does not distinguish
ISP carrier-grade NAT from another upstream router. Forwarding ports on that
router alone will not establish public IPv4 access through upstream NAT.
The screenshot also shows IPv6; the Debian server's public IPv6 address,
default route, and inbound reachability have not been verified.

### Proposed components and routes — not yet agreed

| Component | Proposed role | Constraint |
| --- | --- | --- |
| Domain and public DNS | Give users a hostname and resolve it to the chosen public entry point. | DNS does not create an inbound network route. A changing public address may need dynamic DNS. |
| Nginx Proxy Manager | Terminate HTTPS, manage certificates, and reverse proxy requests to the application. | Requires a reachable entry point; it does not bypass upstream NAT. Keep its administration interface private. |
| Direct hosting | Route public traffic to the server over suitable public IPv4 or IPv6. | Verify addressing, router control, and firewall reachability first. IPv6-only hosting does not serve IPv4-only clients directly. |
| Public gateway over Tailscale | A public gateway terminates HTTPS and forwards web traffic over a private Tailscale connection to Debian. | An external gateway adds cost and operations; it is a candidate, not a requirement. |
| Public tunnel service | An outbound tunnel carries requests from a public entry point to Debian without inbound port forwarding. | Compare upload sizes, request timeouts, bandwidth, hostname rules, and service terms against NAS use before choosing. |

The proposed request flow is: DNS resolves the hostname to a public entry
point; the browser connects there using HTTPS; the entry point forwards web
requests to Arca. Where that entry point runs depends on the route selected.

Cloudflare Tunnel is one tunnel candidate, separate from merely using
Cloudflare DNS. Its published upload limits currently include 100 MB per
request on Free and Pro plans; this needs evaluation for NAS uploads rather
than assuming the service fits. Reading Cloudflare's SSL explanation does not
commit the project to using Cloudflare services.

Next read-only check, run in the Debian server's SSH session:

```bash
ip -6 addr show scope global
ip -6 route show default
```

`-6` selects IPv6. Inspect address prefixes and interfaces: `scope global`
can include private IPv6 addresses, so the output alone does not prove public
reachability. Do not open ports or publish DNS during this check.

### Sources

- [Cloudflare: SSL and TLS](https://www.cloudflare.com/learning/ssl/what-is-ssl/)
- [Cloudflare: DNS](https://www.cloudflare.com/learning/dns/what-is-dns/)
- [Nginx Proxy Manager guide](https://nginxproxymanager.com/guide/)
- [RFC 1918: private IPv4 address space](https://www.rfc-editor.org/rfc/rfc1918.html)
- [Cloudflare Tunnel for public applications](https://developers.cloudflare.com/tunnel/)
- [Cloudflare upload limits](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)
