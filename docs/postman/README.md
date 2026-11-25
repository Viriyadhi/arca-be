# Arca API in Postman

Implementation reference updated on 2026-11-25. This collection covers the
implemented account, folder, file, version and dashboard endpoints. It adds no
backend routes. Dashboard summaries and personal quota reporting are integrated.
The deployment budget and whole-NAS integrity check remain open.

## Files

```text
postman/
├── Arca docs.json
├── Arca-env.json
├── README.md
└── samples/
    ├── upload-v1.txt
    └── upload-v2.txt
```

The collection contains 34 requests in seven folders, with descriptions, request
bodies, sample responses and response checks. The saved examples use fictional
demo data. The environment leaves the password and CSRF token empty, and the
upload samples contain fictional demonstration text.

## Import and sign in

1. Keep the local Django server running at `http://127.0.0.1:8000`.
2. In Postman, choose **Import** and select [Arca docs.json](<Arca docs.json>)
   and [Arca-env.json](Arca-env.json).
3. Select **Arca Local** as the active environment.
4. Set the local `password` value to the existing Django password for `asep`.
   This is not `MYSQL_PASSWORD`. Keep credentials local and do not share/export
   an environment containing passwords, session cookies or live CSRF tokens.
5. Open **Auth** and send **Csrf Cookie**.
6. Send **Login**, then open **Account** and send **Account Details**.

Postman has a separate cookie jar from your browser. Signing into Django admin
in the browser does not sign Postman in. Anonymous `GET /api/csrf/` obtains
the CSRF cookie and returns `{"message": "CSRF cookie ready."}` without
creating an authenticated session. The existing admin login page remains available. Login creates the
session and rotates the CSRF cookie. Collection scripts capture the new token
from `Set-Cookie` and send it as `X-CSRFToken` on unsafe requests. Keep cookies
enabled. The JSON login script escapes special characters in credentials.

For the web version of Postman, select its **Desktop Agent** so requests reach
your laptop's localhost. The desktop application sends requests locally without
that extra agent selection. See [Postman's agent documentation](https://learning.postman.com/v11/docs/getting-started/basics/about-postman-agent).

## Collection layout and run order

| Folder | Contents |
| --- | --- |
| Auth | CSRF bootstrap and login; resets client-side workflow IDs. |
| Account | Current user identity. |
| Folders | Browse Root, Browse Folder, folder details, creation, rename, move, recoverable delete and group restore. |
| Files | Listings, search, sorting, protection, details, downloads, uploads, replacement, rename, move, delete and restore. |
| Versions | History listing and historical download. |
| Dashboard | Partial storage summary and system metrics. |
| Session | Logout ends the Postman session; run last. |

For a full Collection Runner run, keep this order. With `allow_mutations=false`
(the default), the seven folder-changing requests and eight file-changing requests
are skipped. Their individual pre-request scripts enforce this setting.
The remaining 19 requests sign in, browse/download data, read metrics and sign out. Logout ends
the session, so sign in again before sending more authenticated requests.

Browsing assumes you ran `seed_demo --username asep` successfully. **Browse
Root** finds the sibling `Arca Demo` and `Documents` folders by name. **Browse
Folder** returns the folders and files directly inside Documents, captures
`project-notes.txt` as `file_id`, and saves file IDs for ZIP downloads. History
selects an older version. IDs are discovered rather than hard-coded. The write
workflow retains separate `test_*` IDs, so browsing does not select mutation targets.

Use **View documentation** on the collection to read the descriptions and saved
examples together. JSON response examples show sample data, not live data.
Every saved example uses Postman's JSON preview. Downloads actually return file
bytes, the CSRF helper returns JSON, and a successful delete returns an empty
`204` body. Binary downloads and empty deletes have saved documentation summaries
marked `documentation_only: true`, with the response status and content type.
Use these summaries to understand the response; do not expect the server to
return that JSON.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `base_url` | Local Django origin, without a trailing slash. |
| `username`, `password` | Existing application credentials. Password is blank in the import. |
| `csrf_token` | Captured automatically; private runtime value. |
| `allow_mutations` | String `false` by default. Set to `true` to enable folder and file mutation requests. |
| `search_text` | Filename search, initially `notes`. |
| `ordering` | Initially `-modified_at`; also accepts `modified_at`, `name`, `-name`. |
| `upload_file_path` | Relative path `samples/upload-v1.txt`. |
| `replacement_file_path` | Relative path `samples/upload-v2.txt`. |
| `demo_root_id`, `documents_folder_id` | Captured from folder responses. |
| `file_id`, `version_id`, `download_file_ids` | Captured from seeded file/history responses. |
| `run_tag` | Fresh client-side timestamp generated by bootstrap. |
| `test_folder_id`, `test_destination_id`, `test_file_id`, `test_keep_both_id` | Captured only from resources created by the write workflow. |

Uploads require an assigned local quota. Configure a positive local budget and
run `assign_quotas` before seeding or enabling writes; see
[local quota setup](../DATABASE_SETUP.md#quota-setup). A missing quota returns
`quota_not_configured`, and writes beyond the allowance return `quota_exceeded`.

## Upload and write examples

For the Postman desktop application, set the working directory to this
`docs/postman` directory so the sample paths resolve. Alternatively, select the
two sample files in each request's **Body > form-data** file picker. In the web
application, use the file picker with the Desktop Agent; its working-directory
handling differs. See [Postman's working-directory guide](https://learning.postman.com/docs/getting-started/installation/settings/working-directory).

Set `allow_mutations=true` only when you want to create test data, then run the
whole collection in order. Folders creates a `Postman API <run_tag>` folder and
destination subfolder. The destination is renamed, moved to Home and back, then
deleted and restored while empty. Files uploads two sample files. Its rename includes the
run tag so repeated full runs avoid root filename conflicts. It uses separate
`test_*` variables rather than the seeded `file_id`.

The workflow replaces, renames and moves the first new file, then deletes and
restores it. It leaves the created data in your account. Folder deletion is recoverable; no
purge endpoint or automatic cleanup is provided. Start again at bootstrap
for another full run. Repeating individual write requests can cause conflicts
or consume the provisional once-per-file restore allowance. Leave
`allow_mutations=false` when inspecting data you want to preserve.

Requests use multipart form data for upload/replacement. Do not manually set
the multipart `Content-Type`; Postman must generate the boundary. Replacement
sends the complete new file, not just changed bytes. The backend generates the
reverse delta. Upload `201` or replacement `200` with a non-null `warning` means
the content was saved but backup verification could not be confirmed; inspect
state before retrying.

## Implemented API reference

All API paths have trailing slashes. Ownership comes from the session, not a
user ID supplied by the client. JSON request bodies need `Content-Type:
application/json`. Folder/file IDs are positive integers; moving to root uses
JSON `null`.

| Method | Path | Input / response |
| --- | --- | --- |
| GET | `/api/csrf/` | Anonymous; `200 {message: "CSRF cookie ready."}` plus CSRF cookie, no authenticated session. |
| POST | `/api/login/` | Username/password JSON or form; `200` success message and session cookie. |
| POST | `/api/logout/` | No body; `200` success message. |
| GET | `/api/me/` | `200`: id, username, email. |
| GET | `/api/folders/` | Optional `folder_id`; `200 {breadcrumbs: [...], folders: [...], files: [...]}`. Legacy GET `parent_id` returns `400`. |
| POST | `/api/folders/` | `{name, parent_id?}`; `201 {folder: {...}}`. |
| GET | `/api/folders/{id}/` | `200 {folder: {..., breadcrumbs: [...]}}`. |
| PATCH | `/api/folders/{id}/` | Exactly `{name}` or `{parent_id}`; null means Home; `200` folder detail shape. |
| DELETE | `/api/folders/{id}/` | Recoverable active subtree deletion; `204`, empty response. |
| POST | `/api/folders/{id}/restore/` | Group root, no body; `200` folder detail shape. |
| GET | `/api/files/` | Optional `folder_id`, `search`, `ordering`, `protection`; `200 {files: [...]}`. |
| POST | `/api/files/` | Multipart `file`, optional `folder_id`, optional `conflict_action=keep_both`; `201 {file, warning}`. |
| GET | `/api/files/{id}/` | `200 {file: {...}}` with uploader, checksum, version and protection. |
| PATCH | `/api/files/{id}/` | Exactly `{name}` or `{folder_id}`; `200 {file: {...}}`. |
| DELETE | `/api/files/{id}/` | No body; `204`, empty response. |
| PUT | `/api/files/{id}/content/` | Multipart replacement `file`; `200 {file, warning}`. |
| GET | `/api/files/{id}/download/` | Binary current-file attachment. |
| POST | `/api/files/download/` | Optional `file_ids` and/or `folder_ids` arrays, at least one selected item; recursive ZIP attachment with empty directories. |
| POST | `/api/files/{id}/restore/` | No body; `200 {file: {...}}`. |
| GET | `/api/files/{id}/versions/` | `200 {file, version_count, versions: [...]}`, newest first. |
| GET | `/api/files/{id}/versions/{version_id}/download/` | Reconstructed attachment; version row ID, not version number. |
| GET | `/api/dashboard/` | Filesystem metrics and unfinished protection/compression fields. |
| GET | `/api/dashboard/system/` | CPU/RAM and monitoring-module process uptime. |

Root is the signed-in user's storage root, represented by `/`; it is not an
`Arca Demo` folder or the server's disk root. `Arca Demo`, `Documents`, `Reports`
and `Examples` are seeded sibling folders directly inside it. IDs in saved
examples are illustrative; scripts discover the actual IDs by name.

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

The updated seeder creates this structure. Documents has three sample files
and the University subfolder; University contains Semester One, which contains
Assignments. The nested folders start empty of files. To add these folders to an
existing demo, rerun `seed_demo --username asep` from the backend directory.
It reuses existing folders and skips existing files without changing them.

**Browse Root** calls `/api/folders/` for immediate contents of `/`. **Browse
Folder** calls `/api/folders/?folder_id={{documents_folder_id}}` for immediate
contents of Documents. Both return three top-level arrays: `breadcrumbs`,
`folders` and `files`. Contents do not recurse. To go deeper, use a returned child folder ID as the next `folder_id`.
Folder Details keeps its existing metadata response with nested
`folder.breadcrumbs`, which excludes synthetic Home, rather than contents.

For frontend migration, replace the former two calls for subfolders and files
with one `/api/folders/?folder_id={id}` call. Rename the browsing query parameter
from `parent_id` to `folder_id`. GET `/api/folders/` rejects `parent_id` with `400`
even when `folder_id` is also present. Folder creation JSON and folder metadata
continue using `parent_id`.

File and folder objects retain their IDs and user-relative display `path`, such
as `/Documents/project-notes.txt`, without exposing internal storage paths.
Combined browsing has no `context` envelope. An empty folder keeps its
`breadcrumbs` and returns `folders: []` and `files: []`. Its file entries have the same
fields as `/api/files/`. Keep `/api/files/` for file-specific search, sorting and
protection filtering: nonblank `search` matches filenames across the owner's
active storage, and `protection` accepts `all` or `unprotected`. Folder names are
case-sensitive. See the [Files API handoff](../files-api.md) for field definitions.

Root breadcrumbs are exactly `[{"id": null, "name": "Home"}]`. Browse Folder
returns Home followed by Documents with the captured `documents_folder_id`.
For Assignments in the tree above, show
`Home > Documents > University > Semester One > Assignments`: each existing
ancestor and the current folder appears once, in root-to-current order. Each
entry contains only `id` and `name`. Use its ID as `folder_id` to navigate;
Home has `id: null`, so omit the query parameter to return to root. Display
`path` strings remain readable metadata; requests use IDs. The browse scripts
check the exact root Home breadcrumb and selected Documents breadcrumb IDs
while retaining the existing file/ZIP ID capture.

The dashboard measures containing filesystems, so primary/redundancy paths on
the same disk can report identical totals. Its protection and compression
statistics use active current files across the NAS. Preview entries belong to
the signed-in user. Personal quota uses the separate `GET /api/me/quota/` route.
See [dashboard and quota API](../dashboard-quota-api.md) for calculation rules,
unavailable values and response fields. Historical rollback, trash listing
and purge are not included.

## Errors and troubleshooting

| Result | Check |
| --- | --- |
| Unable to connect | Start MySQL and Django; check port and local Postman agent. |
| Login `403` | Bootstrap CSRF first, keep cookies enabled, and keep the same hostname throughout. |
| Account/dashboard `403`, Files `401` | Sign in inside Postman; browser cookies are separate. |
| `400` | Read the validation message; inspect body types, naming conflicts and restore eligibility. |
| `404` | Check discovered IDs, ownership and whether content is missing. |
| `405` | Use the documented HTTP method. |
| Replacement `415` | Send multipart form data with exactly one file. |
| `503` | Storage/database/metrics/reconstruction unavailable; inspect state before retrying writes. |
| `507` | Insufficient filesystem workspace or capacity. |
| No files in a folder | In the browse response, `files: []` means no immediate files; check `folders` for subfolders. |
| Skipped writes | Expected while `allow_mutations=false`. |
| Upload cannot read a file | Select the supplied sample file or fix the working-directory path. |

Files errors use `error` or `errors`; account errors commonly use `detail`.
CSRF rejection can return HTML. Check response status and content type before
parsing JSON. `204` and downloaded attachments have no JSON body.

Mutation skipping uses Postman's documented [skipRequest pre-request method](https://learning.postman.com/docs/tests-and-scripts/write-scripts/postman-sandbox-reference/pm-execution).
CSRF capture reads `Set-Cookie`; the session itself remains in Postman's cookie
jar. Keep runtime credentials/tokens out of exported/shared environments.

## Sharing with the team

The collection, blank environment template, this guide and fictional sample
files can be versioned together so teammates can import the same requests.
Review the JSON before sharing or committing: keep passwords, live CSRF tokens,
session cookies and private response data out of it. Keep local runtime reports
and exports containing credentials out of GitHub.

Put private exports in `docs/postman/local/`; Git ignores that directory.
Generated reports under `docs/postman/newman/` or the root `newman/` directory
are ignored too. Keep the shared `Arca-env.json` template's password and token
values empty; enter real credentials in Postman's local environment instead.

## Verification

The collection was exercised with Newman 6.2.3 against a disposable local SQLite
database, temporary primary/history/redundancy roots and an isolated HTTP server.
The normal application database and staging were not used. Both default browsing
and opt-in writes were run, including repeated full write runs. This validates
the request scripts and current API flows; it does not claim frontend,
production deployment or MySQL concurrency validation for this collection.

## Folder operations

Rename and move preserve IDs, descendant relationships, history/copy paths and
quota usage. Use `parent_id: null` for Home. Requests accept exactly one of
`name` and `parent_id`; combining them is rejected. Case-sensitive name conflicts
and self/descendant moves return `400`. Other users' IDs return `404`.

**Download Selected Files And Folder** uses the existing ZIP endpoint. It
recursively includes active owned files and empty directories, keeps paths
relative to Home, and deduplicates overlapping selections. Deleted contents,
history, backup copies and untracked files are excluded. Missing source bytes
fail the whole preparation without automatic recovery.

Folder delete retains the active subtree as a recovery group. Only the group
root can restore it, at the original parent/name, with all-or-nothing validation.
Previously deleted files and subfolder groups remain deleted. Individual-file
restore cannot bypass a group or hidden parent. Group restore consumes each
included file's one-successful-restore allowance. A folder can be deleted again.
If any included file has already used its allowance, restore returns HTTP 400
and the whole group stays deleted. Retained quota usage
is unchanged. The runner demonstrates this on the newly created empty
destination; it does not delete seeded folders.
