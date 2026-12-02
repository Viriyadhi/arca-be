# Local database setup

Use your own local MySQL database for development and frontend integration.
Do not point these commands at the shared NAS or staging database.

Follow [Development setup](development.md) for MySQL installation, creation of
`arca_dev` and `arca_app`, committed migrations, storage directories and a local
Django account. Install all dependencies with `pip install -r requirements.txt`.

The merged settings load a local `.env` file through `python-dotenv`. Exported
environment variables take precedence. Keep `.env` ignored and never share it.
For local development, its database entries can be:

```env
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=arca_dev
MYSQL_USER=arca_app
MYSQL_PASSWORD=YOUR_LOCAL_DATABASE_PASSWORD
```

Replace the placeholder locally. The MySQL password is separate from the Django
login password. No shared-server address or shared password is required.

## Quota setup

Uploads and replacements now require an assigned quota. The default
`ALLOCATABLE_STORAGE_BYTES=0` means no budget has been configured; it is not an
unlimited allowance. Choose an explicit local test budget before assigning
quotas. For example, this **local test budget only** assigns 10 MiB per user
from a 40 MiB budget; it does not select the deployment budget. Run only against
your local database:

```bash
export ALLOCATABLE_STORAGE_BYTES=41943040
.venv/bin/python manage.py assign_quotas
```

PowerShell:

```powershell
$env:ALLOCATABLE_STORAGE_BYTES = "41943040"
.\.venv\Scripts\python.exe manage.py assign_quotas
```

Keep the budget in your local environment or ignored `.env` for subsequent
assignment commands. `GET /api/me/quota/` reports your signed-in user's limit,
used bytes and remaining bytes.

The command creates missing quotas using one quarter of that configured budget
per user, for up to four existing users. Existing quotas are preserved, not reset.
Run it before seeding files. Without a quota, writes return an actionable
`quota_not_configured` error instead of silently bypassing enforcement.

The approved quota accounting (2026-11-25) sums retained
`FileVersion.size_bytes`, including current versions and deleted-but-retained
files. Redundant copies and compressed delta sizes are not charged separately.
The deployment budget remains undecided.

Before staging, verify the four intended application accounts against the
configured budget using the read-only check:

```bash
.venv/bin/python manage.py assign_quotas --check USER1 USER2 USER3 USER4
```

Replace the placeholders with the intended application usernames. A mismatch,
missing quota, inactive account or extra quota holder causes the check to fail.
Existing quota limits are preserved. Do not run assignment blindly on a database
containing separate administrative accounts.
