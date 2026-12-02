# Dashboard and quota API

[Back to README](../README.md)

Approved 2026-11-25. All three requests require an authenticated Django session.
Dashboard statistics cover all current active files on the NAS. The personal
quota and unprotected-file preview are restricted to the signed-in user.

## Dashboard

`GET /api/dashboard/` returns:

| Field | Meaning |
| --- | --- |
| `scope`, `generated_at`, `message` | NAS scope, response timestamp and greeting/status text. |
| `state` | `all_protected`, `needs_attention`, or null for an empty or unavailable measurement. |
| `storage.primary`, `storage.redundancy` | Existing containing-filesystem capacity metrics, including available status, total, used and free bytes, and used percentage. |
| `protection` | Total, protected and unprotected original bytes, corresponding file counts, percentage and status. |
| `compression` | `original_bytes`, `redundancy_bytes`, `space_saved_bytes`, `ratio`, `status`. |
| `unprotected` | Global file count, signed-in owner's accessible count and up to three largest accessible files. |
| `integrity` | Whole-NAS check timestamp, result and error count are null, with status `not_measured`. |

Protection uses the recorded SHA-256 verification result for the current
version and the existing copy path, size and metadata checks. Pending,
failed, missing and stale copies are unprotected. Dashboard requests do not
start verification or recovery jobs or hash file contents again. Later
same-size corruption may require a separate integrity check to detect.

For example, 650 GB of protected current originals out of 820 GB of current
originals gives 79.27% protection. If those same 650 GB have 500 GB of
verified redundant copies, the saving is 150 GB and compression ratio is 1.30.
The totals include both compressed and uncompressed verified copies.
Historical deltas, deleted-retained files and other filesystem occupancy are
excluded from these protection/compression calculations.

Known zero-byte totals yield a null percentage or ratio when the denominator
is zero. File counts determine the protection layout, including zero-byte
unprotected files. Unmeasurable protection/compression values are null with
status `unavailable`; known original totals can still be returned. Preview
entries contain `id`, `name`, `extension`, `size_bytes` and
`verification_status`. Missing/failed verification does not imply a full
backup drive; use the actual status instead of inventing a cause.

Disk metrics describe the containing filesystem. History, retained deletions
and working files may occupy that filesystem. Actual mount identity and
permissions require staging verification.

## System metrics

`GET /api/dashboard/system/` retains CPU and RAM fields, adds
`system.uptime_seconds` (elapsed time since the OS booted), and retains
`system.process_uptime_seconds` (time since the monitoring module initialized).
Collection failures return HTTP 503. Use the server uptime for the dashboard
panel and footer.

## Personal quota

`GET /api/me/quota/` returns `limit_bytes`, `used_bytes` and
`remaining_bytes`. A missing quota returns HTTP 400 with
`code: quota_not_configured`. A temporary database error returns HTTP 503
with a JSON `detail` message.

Quota use sums the logical full sizes of all retained versions, including
deleted-retained files. A 120 MB current version, 100 MB older version and
30 MB deleted file consume 250 MB of allowance, independently of compression.
Deleting and restoring do not release or double-count the allowance.
Physical capacity is checked separately.

The budget remains undecided. Once a budget is configured, the read-only
`assign_quotas --check USER1 USER2 USER3 USER4` verifies equal allocation
without resetting existing limits. See [quota setup](DATABASE_SETUP.md#quota-setup).
