# API proposals and design examples

[Back to README](../README.md)

These are dated design drafts, not a list of implemented endpoints. The Files
methods/routes explicitly agreed in the [README baseline](../README.md#files-development-reference--agreed-2026-10-13)
take precedence. The current source includes Files/versioning routes; older
review notes are not a current routing audit.

**Implementation update — reviewed 2026-11-06:** session authentication uses
`/api/login/`, `/api/logout/` and `/api/me/`; the `/api/auth/*` routes below are
older proposals, not aliases. The backend also exposes partial
`/api/dashboard/` and `/api/dashboard/system/` responses from `dashboard`.
The proposed complete dashboard schemas, cached collection and refresh behavior
below are not implemented. `psutil==7.2.2` is now in `requirements.txt`.
See the [README's current API summaries](../README.md#authentication-api)
for implemented behavior and remaining integration work.

Implementation update 2026-11-25: the approved dashboard and quota behavior
is documented in [dashboard and quota API](dashboard-quota-api.md). The draft
fields and examples below are historical proposals; the current response
retains the implemented field names. Logical full-version quota accounting
is approved; the actual allocatable budget is still open.

Dashboard/account/quota route names, response schemas, sampling and refresh
choices below remain proposed unless separately marked agreed. JSON examples
are synthetic mockup data. Later confirmed search, deletion, compression and
version-chain decisions are summarized in the README and [architecture](architecture.md).

## API mapping from the Dashboard and Files designs — status by area

Dashboard references were reviewed on 2026-10-09; the complete Files-section
review below was performed live on 2026-10-12. On 2026-10-13 the user agreed
the Files development baseline in the README. Other areas and details not explicitly
approved remain proposals; agreement is not implementation verification.
 The Files review includes upload
dialogs and per-file version-history/download dialogs. The standalone Versions
page and account dialogs remain outside that review's scope.

| Area | Routes (Files baseline agreed; other routes proposed) | Purpose |
| --- | --- | --- |
| Accounts | `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/me/` | Authenticate and supply the account name shown in the header. Public signup is not required for the four-user deployment. Authentication mechanism remains to be agreed. |
| Personal quota | `GET /api/me/quota/` | Return the equal fixed limit, used and remaining bytes, and current/history/deleted-retained usage breakdown. The exact accounting basis is still undecided. |
| Dashboard | `GET /api/dashboard/` | Return whole-NAS protection coverage, compression savings, primary/secondary capacity, and integrity-check summary. Personal quota is shown separately. Any unprotected-file preview remains restricted to files the requester may access. |
| Browsing | `GET /api/files/`, `GET /api/folders/?folder_id={id}`, `GET /api/folders/{id}/` | List/search authorized files and folders; supply folder children and breadcrumb metadata. Propose protection filtering, ordering by name/modified time, pagination, and counts needed for “5 of 128 files”. |
| File details | `GET /api/files/{id}/` | Supply the detail panel: name/type, user-relative location, byte size, modification time, uploader, current version, checksum, redundant-copy information, compression information, and verification/protection state. |
| File/folder changes | `POST`, `PATCH`, `DELETE`, and content `PUT` (Files baseline agreed) | Upload files or create folders; rename or move using metadata fields; replace identified file content through versioning; delete with semantics still to be agreed. Keep primary filesystem and metadata consistent and restrict destinations to authorized storage roots. |
| Downloads | `GET /api/files/{id}/download/`, `POST /api/files/download/` (agreed) | Download an authorized current file, or selected files as one ZIP. Updated 2026-10-12 from the live Download selection dialog; exact bulk request/response and archive-generation contracts remain proposed. |
| Version history | `GET /api/files/{id}/versions/`, `GET /api/files/{id}/versions/{version_id}/download/`, `POST /api/files/{id}/versions/{version_id}/restore/` (restore route remains proposed) | List history and obtain or restore a verified reconstructed version. Restore effects on current content/history remain undecided. Latest complete file plus reverse deltas agreed 2026-10-23; this does not approve the historical restore route. |

## Dashboard-focused proposal from the supplied references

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
refresh intervals remain proposed. The split was agreed in this design review;
the partial implementation is described in the update above.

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

### Dashboard layouts and greeting — clarified 2026-10-09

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

### Proposed dashboard response types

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

### Proposed system metrics response types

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

### System collection and refresh — proposed, 2026-10-09

Read metrics on the Debian NAS server, not in the browser or from the Django
process alone. At the 2026-10-09 review, the proposed Python dependency `psutil`
was not listed in the inspected backend requirements. No dependency or
collector was installed by that design discussion; see the implementation
update above for the current dependency status.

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

### Final proposed dashboard JSON example — 2026-10-09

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

### Final proposed separate system JSON example — 2026-10-09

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

Current browsing revision agreed 2026-11-08: `/api/folders/` returns immediate
`folders` and `files` arrays plus top-level `breadcrumbs`, with optional
`folder_id` and no recursion
or `context` envelope. Legacy GET `parent_id` returns `400`; POST folder creation
and metadata `parent_id` stay unchanged. `/api/files/` retains file-specific
search/filter/sort behavior. Browse breadcrumbs start with Home (`id: null`),
then ancestors through the current folder once each in order. Omit `folder_id`
for Home. Folder Details retains nested breadcrumbs without synthetic Home.
This settled contract supersedes older browsing
suggestions above; other proposed response fields retain their proposal status.
