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

## Authentication API

Arca uses Django session-based authentication to manage user access. Users must log in before accessing protected endpoints, such as the dashboard.

### 1. Login

**Endpoint:** `POST /api/login/`

Authenticates a user using their username and password. If the credentials are valid, Django creates an authenticated session and returns a success message. The client must retain the session cookie for subsequent authenticated requests.

**Request Body:**

```json
{
  "username": "testadmin",
  "password": "your_password"
}
```

**Successful Response — `200 OK`:**

```json
{
  "message": "Login successful"
}
```

**Failed Response — `401 Unauthorized`:**

```json
{
  "detail": "Invalid username or password"
}
```

### 2. Logout

**Endpoint:** `POST /api/logout/`

Logs out the currently authenticated user and invalidates their login session. This endpoint requires an authenticated session.

**Successful Response — `200 OK`:**

```json
{
  "message": "Logout successful"
}
```

Unauthenticated requests are rejected because the endpoint requires authentication.

### Authentication Workflow

1. Send a `POST` request to `/api/login/` with valid credentials.
2. Store and send the session cookie with subsequent requests.
3. Access protected endpoints, such as `/api/me/` and `/api/dashboard/`.
4. Send a `POST` request to `/api/logout/` when finished.

**Note:** Session-based authentication uses cookies. CSRF protection must be configured appropriately for browser-based requests, especially for state-changing operations such as logout.
