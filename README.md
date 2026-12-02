# Arca Backend

Django backend for **Web-Based NAS with Version Control**: multi-user file
management, linear version history, and compression-aware redundant storage.

**In development:** Files operations, version history, verified redundant copies,
and the core individual-file recovery service are implemented. Downloads do not
automatically repair missing primary files. See the [Files API handoff](docs/files-api.md)
for current behavior, tests, and open decisions. Account session APIs, quota
enforcement and dashboard reporting are integrated. The deployment quota budget,
frontend integration and public HTTPS deployment remain unfinished.

## Local development

Requires Python 3.14, MySQL 8.4, Git, and the `xdelta3` executable on `PATH`.
Python dependencies are pinned in [requirements.txt](requirements.txt).

For a new clone, follow [development setup](docs/development.md). Once the
virtual environment and database are ready and `MYSQL_PASSWORD` is set:

**Linux**

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

**Windows / PowerShell**

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open [Django admin](http://127.0.0.1:8000/admin/) with a local application account.
Keep MySQL local and credentials out of Git. Use committed migrations when
setting up a clone; generate migrations when changing models.

## Django apps

| App         | Responsibility                                                                       |
| ----------- | ------------------------------------------------------------------------------------ |
| `accounts`  | Application users and authentication.                                                |
| `files`     | Ownership, real file/folder paths, browsing, uploads, downloads and file operations. |
| `versions`  | Linear history, xdelta3 reverse deltas and verified historical reconstruction.       |
| `storage`   | Compression selection, redundant copies, verification and current-file recovery.     |
| `quotas`    | Quota assignment, logical retained-version usage and upload/replacement enforcement. |
| `dashboard` | Whole-NAS protection, compression, filesystem and separate system metrics. |

These are the six agreed custom apps. `config` is the Django project package.
See [architecture](docs/architecture.md) for responsibilities and constraints.

## Authentication API

The backend integrates Django session authentication through Django REST
framework with these existing routes:

| Method | Endpoint | Behavior |
| ------ | -------- | -------- |
| `GET` | `/api/csrf/` | Set the CSRF cookie without creating an authenticated session. |
| `POST` | `/api/login/` | Authenticate with `username` and `password`; create a session. |
| `POST` | `/api/logout/` | End the authenticated session. |
| `GET` | `/api/me/` | Return the authenticated user's ID, username and email. |

Keep the session cookie for subsequent requests. State-changing requests,
including login and logout, require a valid CSRF cookie and token. Login rotates
the token; subsequent requests must use the updated value.

After five failed logins for the same account name and client IP within five
minutes, `POST /api/login/` returns HTTP 429 with `Retry-After` in seconds until
the window expires. Normal incorrect credentials still return HTTP 401. The API
uses the address supplied by the server as `REMOTE_ADDR`; deployments behind a
proxy need to verify how the real client address is passed before public access.

The API CSRF bootstrap is available; frontend session/cookie integration and
deployment validation remain unfinished. The `/api/auth/*` paths in
[API proposals](docs/api-proposals.md) are older proposals, not route aliases.

Quota assignment, usage reporting at `GET /api/me/quota/`, and upload/replacement
enforcement are integrated on this branch. Configure an explicit budget and assign
local quotas before seeding or uploading; see [local quota setup](docs/DATABASE_SETUP.md#quota-setup).
Logical full-version accounting was approved on 2026-11-25. The deployment budget
still needs confirmation.

## Dashboard API

The dashboard currently exposes two session-authenticated routes:

| Method | Endpoint | Current behavior |
| ------ | -------- | ---------------- |
| `GET` | `/api/dashboard/` | Whole-NAS protection, compression and filesystem usage; unprotected preview restricted to the signed-in user. |
| `GET` | `/api/dashboard/system/` | CPU, RAM, server uptime and monitoring-module uptime. |

Filesystem usage measures the containing filesystem, not each directory; paths on
one filesystem can report identical capacity figures. Protection and compression
use current active files and their verified redundant copies. The personal quota
is reported separately through `GET /api/me/quota/`. The whole-NAS integrity
check remains unmeasured. See [dashboard and quota API](docs/dashboard-quota-api.md)
for fields and calculation rules; staging/browser verification remains pending.

The views and routes live in the `dashboard` app; `accounts` owns authentication
and account information. The six-app responsibility boundary above remains the
agreed architecture.

## Files development reference — agreed 2026-10-13

This table remains the development baseline, including the recovery route
approved on 2026-10-23, combined browsing agreed 2026-11-08, and folder
management/recoverable subtree deletion agreed 2026-11-12.
Browsing returns three top-level arrays: `breadcrumbs`, immediate `folders` and
`files`, without recursion or a `context` envelope. Breadcrumbs start with
`{"id": null, "name": "Home"}`, followed by ancestors through the selected folder
once each. Home opens root by omitting `folder_id`. GET `parent_id` is rejected
with `400`; POST folder creation and metadata retain `parent_id`. This does not
claim every feature is finished or deployed.

| Feature               | Operation                                                               | Method   | Agreed endpoint / input                           |
| --------------------- | ----------------------------------------------------------------------- | -------- | ------------------------------------------------- |
| Browsing              | List breadcrumbs, immediate folders and files; omit folder ID for root               | `GET`    | `/api/folders/?folder_id={id}`                    |
| File listing         | File-specific listing, search, filtering and sorting                     | `GET`    | `/api/files/?folder_id={id}`                      |
| Navigation            | Folder information and breadcrumbs                                      | `GET`    | `/api/folders/{id}/`                              |
| Search/filter/sort    | Search names, filter unprotected files, sort results                    | `GET`    | `/api/files/` with query parameters  |
| File details          | Metadata, uploader, version, SHA-256, compression and protection status | `GET`    | `/api/files/{id}/`                                |
| Upload                | Upload a new file                                                       | `POST`   | `/api/files/`                                     |
| Upload conflicts      | Keep Both, using an available suffixed name                             | `POST`   | `/api/files/` with `conflict_action=keep_both`    |
| Upload conflicts      | Replace current content while preserving version history                | `PUT`    | `/api/files/{id}/content/`                        |
| Download              | Download the current file                                               | `GET`    | `/api/files/{id}/download/`                       |
| Download              | Download selected files/folders as one recursive ZIP                                      | `POST`   | `/api/files/download/` with `file_ids` and/or `folder_ids`    |
| Rename                | Change the filename                                                     | `PATCH`  | `/api/files/{id}/` with `name`                    |
| Move                  | Change the destination folder                                           | `PATCH`  | `/api/files/{id}/` with `folder_id`               |
| Delete                | Delete the selected file                                                | `DELETE` | `/api/files/{id}/`                                |
| Deleted-file recovery | Recover a deleted file; approved 2026-10-23                             | `POST`   | `/api/files/{id}/restore/`                        |
| Folder creation       | Create a named folder                                                   | `POST`   | `/api/folders/`                                   |
| Folder rename/move    | Exactly one name or parent; null parent moves to Home                   | `PATCH` | `/api/folders/{id}/` with `name` or `parent_id` |
| Folder delete         | Recoverably delete the active subtree                                  | `DELETE` | `/api/folders/{id}/` |
| Folder recovery       | Restore the deletion-group root at its original parent/name             | `POST` | `/api/folders/{id}/restore/` |
| Version history       | List current and historical versions                                    | `GET`    | `/api/files/{id}/versions/`                       |
| Version history       | Download a selected historical version                                  | `GET`    | `/api/files/{id}/versions/{version_id}/download/` |

- Filename search covers the signed-in user's files across their own folders.
  Folder names are case-sensitive.
- Upload completion, backup processing and successful verification are separate
  stages. Pending verification counts as unprotected.
- Deleted-file recovery uses the original folder/name and requires no JSON body;
  session authentication and CSRF protection apply. A conflict preserves retained
  contents. **One successful recovery per file lifetime is provisional and still
  needs team confirmation.**
- Folder recovery is all-or-nothing, leaves earlier deletions deleted, and
  consumes included files' recovery allowance. A folder can be deleted again.
  If any included file has used its allowance, restoring the whole folder is
  blocked. IDs, history, copies and retained
  quota usage stay unchanged. See [API details](docs/files-api.md).
- Cancel Upload effects, replacement preconditions, ZIP limits,
  and retained-data policies still have open details. Additional routes need a
  scope revision; historical rollback and a trash/purge API are not approved here.

Design evidence and the 98-frame inventory are in [Files design](docs/files-design.md).
`Main Page` in Arca NAS is the current design reference; the older
`Bertrand - WIP` reviews are retained as historical evidence.

## Arca infrastructure planning

- Primary storage holds current files in a real directory tree. Secondary storage
  holds redundant copies and compressed reverse deltas: latest v3 → v2 → v1.
- Use Zstandard initially. Keep a compressed redundant copy only when strictly
  smaller; otherwise keep an uncompressed copy. Verify original-byte SHA-256
  before marking content protected. Version deltas remain Zstandard-compressed.
- Four application users receive equal quarters of an allocatable budget; its
  size remains open. Quotas count logical full-version sizes, including history
  and deleted-retained files.
- Public HTTPS access is core. SSH and MySQL stay private; the ingress route is
  undecided. Operators prepare disks and mounts outside the Arca UI.

These are agreed design constraints, not a completed deployment. See
[architecture decisions](docs/architecture.md) and [deployment planning](docs/deployment.md).

## Documentation

| Guide                                  | Contents                                                            |
| -------------------------------------- | ------------------------------------------------------------------- |
| [Development](docs/development.md)     | Local setup, environment variables, MySQL and Git workflow.         |
| [Files API](docs/files-api.md)         | Implemented request/response behavior and frontend integration notes. |
| [Architecture](docs/architecture.md)   | Agreed storage model, app boundaries, versioning and quotas.        |
| [Files design](docs/files-design.md)   | Historical UI reviews, frame links and unresolved design details.   |
| [API proposals](docs/api-proposals.md) | Draft dashboard/account/quota routes, schemas and sample JSON.      |
| [Deployment](docs/deployment.md)       | Proposed frontend and API hosting, public demo addresses, and open checks. |

[AGENTS.md](AGENTS.md) records project constraints and the development workflow.
