# Development setup

[Back to README](../README.md)

The Windows walkthrough below includes the shared database setup and Git
workflow. Install `xdelta3` separately and ensure `xdelta3 -V` works in the
terminal; it is an external executable, not a pip dependency.

## Linux quick start with an existing MySQL installation

From your backend checkout, with Python 3.14 and MySQL 8.4 installed:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
read -rs -p "MySQL password: " MYSQL_PASSWORD
export MYSQL_PASSWORD
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Create the database/account using the SQL in Step 5 if you have not done so.

## Environment and local storage

| Variable | Default / requirement |
| --- | --- |
| `MYSQL_PASSWORD` | Required; use your own local database password. |
| `MYSQL_DATABASE` | `arca_dev` |
| `MYSQL_USER` | `arca_app` |
| `MYSQL_HOST` | `127.0.0.1` |
| `MYSQL_PORT` | `3306` |
| `ALLOCATABLE_STORAGE_BYTES` | `0` (unconfigured); set a positive local budget before `assign_quotas`. |
| `PRIMARY_STORAGE_PATH` | `../test-storage/primary`, relative to the checkout's location. |
| `VERSION_STORAGE_PATH` | `../test-storage/secondary/versions`, relative to the checkout's location. |
| `REDUNDANCY_STORAGE_PATH` | `../test-storage/secondary/redundancy`, relative to the checkout's location. |

Create the configured storage roots before file operations. For the local defaults,
run from the backend checkout:

```bash
mkdir -p ../test-storage/primary ../test-storage/secondary/versions ../test-storage/secondary/redundancy
```

Or in PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path "..\test-storage\primary", "..\test-storage\secondary\versions", "..\test-storage\secondary\redundancy"
```

Server storage roots must point to operator-prepared storage. These test folders
are local development defaults. Settings load a local `.env` through `python-dotenv`; exported environment
variables take precedence. Never commit credentials.

Folder rename, move, deletion and restore require no-overwrite directory moves:
Linux uses `renameat2(RENAME_NOREPLACE)` and Windows uses `os.rename`. Other
platforms fail these operations safely. Windows behavior still needs a native
Windows integration run; the Linux suite does not establish Windows readiness.

## Local demo data

For an existing active local user, run this from the backend terminal with the
normal MySQL environment configured:

```bash
.venv/bin/python manage.py seed_demo --username asep
```

Assign the existing local user a quota before seeding; see
[local quota setup](DATABASE_SETUP.md#quota-setup). The command only accepts local MySQL `arca_dev` with `DEBUG=True`, and existing
storage roots under `../test-storage/`. It creates four sibling root folders
(`Arca Demo`, `Documents`, `Reports` and `Examples`), plus
`Documents/University/Semester One/Assignments` and eight small files, under
1 MB of sample content. Four files have verified redundant copies, and
`project-notes.txt` has three versions. The command uses the normal folder,
upload, replacement and protection services. Documents contains three files
and the University subfolder. Rerun this command to add the nested folders to
an existing demo; existing files and folders are reused.

Reruns skip existing filenames, including edited or deleted samples, without
changing their content, history or protection. No accounts are created and no
data is cleared. A failed run keeps completed work; already-created partial
samples are also skipped on rerun rather than overwritten.

The command prints the root browsing API path. `/api/folders/` returns
`breadcrumbs`, immediate `folders` and active `files` at the user's storage root. `Arca Demo` is
an ordinary folder inside that root. To open a child folder, pass its ID as
`folder_id` to `/api/folders/` for breadcrumbs and both immediate arrays; there
is no recursion. Breadcrumbs start with Home (`id: null`), followed by ancestors
through the selected folder once each. Omit `folder_id` to open Home.
`/api/files/` remains available for file-specific listing, search, filtering and
sorting. Legacy GET `parent_id` is rejected; POST folder creation and metadata
retain `parent_id`. `/api/folders/{id}/` keeps its details response and nested
`folder.breadcrumbs`, which excludes synthetic Home.

If you already seeded the older layout, where `Documents`, `Reports` and
`Examples` sit inside `Arca Demo`, move those existing folders to root with:

```bash
.venv/bin/python manage.py flatten_demo_folders --username asep
```

Run this in the same local MySQL environment as `seed_demo`. It moves only
those three demo folders that still sit inside `Arca Demo`, preserving their
IDs, file contents, version history and redundant copies. It keeps `Arca Demo`
and refuses a move if a destination already exists. It does not overwrite or
reseed existing files. Refresh **Browse Root** in Postman afterwards to discover
the folders in their new locations.

## Postman API collection

Import the collection and local environment from [Postman setup](postman/README.md).
Requests are grouped by resource, with examples and session/CSRF handling.
Folder creation and file-changing requests require explicit opt-in through
`allow_mutations`. No password is included in the import files.

## Automated tests

Run from the backend checkout after installing requirements and `xdelta3`:

```bash
.venv/bin/python -B manage.py test accounts dashboard files storage versions quotas --settings=config.test_settings
```

PowerShell:

```powershell
.\.venv\Scripts\python.exe -B manage.py test accounts dashboard files storage versions quotas --settings=config.test_settings
```

The test settings use a temporary SQLite database without loading the normal
database credentials. Each filesystem test creates temporary primary/secondary
roots and removes them afterwards. Production/test-storage files are not used.
The `-B` flag avoids generating Python bytecode files.

SQLite verifies lifecycle, permissions, CSRF, failure handling, compression and
reconstruction. Its test collation approximates the case-sensitive MySQL
collation, but SQLite cannot verify MySQL row locks. Six row-lock/concurrency tests
are skipped on SQLite.

On Linux with `mysqld` on `PATH`, run the same suite including row-lock tests:

```bash
.venv/bin/python -B scripts/test_mysql.py
```

This script starts a separate MySQL instance in a private temporary directory,
with networking and MySQL X Protocol disabled. It uses `--no-defaults`, so it
does not load the normal server configuration. It connects only through its
own socket, runs the tests, stops that instance and removes its temporary data.
No development/production MySQL account or database is used. Do not run as root.
Allow temporary space for initializing MySQL itself, in addition to test files.

The internal `ARCA_TEST_MYSQL_SOCKET` setting is for a disposable test instance
only; it is set automatically by this script. The test command creates and
deletes its test database. Do not point that setting at a shared server.

For frontend work, use the [implemented Files API guide](files-api.md). Account
bootstrap, quotas and the open product decisions listed there remain separate
integration work.

## 1. Install the tools

Install these on Windows:

- [Python 3.14, 64-bit](https://www.python.org/downloads/windows/)
- [MySQL Community Server 8.4](https://dev.mysql.com/downloads/mysql/), choose the Windows MSI installer.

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

Continue on the same task branch. When you need updates from `develop` or
are preparing a pull request, first commit or stash your work, then integrate them:

```powershell
git checkout feat/file-upload
git fetch origin
git merge origin/develop
```

`fetch` downloads remote updates; `merge` incorporates them into your task branch without rewriting commits.
Do not create a new branch for the same task every session.
If the task branch also changed on another machine, update it with
`git pull --ff-only origin feat/file-upload` before merging `origin/develop`.
If Git reports conflicts or divergent histories, resolve them before continuing; do not force-push to bypass them.

### Push your work

Test and commit your changes before pushing. Sync with `develop` when needed
for collaboration or pull-request readiness; a backup push does not require a merge every time.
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
Settings load a local `.env` through `python-dotenv`; exported environment
variables take precedence. Never commit credentials.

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
