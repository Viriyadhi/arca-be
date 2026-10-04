# Arca Backend

## 1. Install the tools

Install these on Windows:

- [Python 3.14, 64-bit](https://www.python.org/downloads/windows/)
- [MySQL Community Server 8.4](https://dev.mysql.com/downloads/mysql/) — choose the Windows MSI installer.

Use MySQL Configurator to set a root password and configure a Windows service.
Keep port **3306**, and leave **Open Windows Firewall ports for network access** unchecked.
See the [official Windows installation guide](https://dev.mysql.com/doc/refman/8.4/en/windows-installation.html).

Use **PowerShell** for the commands below.

## 2. Clone and install packages

Copy the HTTPS clone URL from the repository's GitHub **Code** menu:

```powershell
git clone https://github.com/Viriyadhi/arca-be.git
cd arca-be
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 3. Keep MySQL local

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

## 4. Create your database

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

## 5. Give Django your password

Back in PowerShell, enter the password you chose for `arca_app`:

```powershell
$dbPassword = Read-Host "MySQL password" -AsSecureString
$env:MYSQL_PASSWORD = [System.Net.NetworkCredential]::new("", $dbPassword).Password
```

`-AsSecureString` hides your input; `$env:MYSQL_PASSWORD` supplies it to Django.

Keep `os.environ["MYSQL_PASSWORD"]` in settings. Do not put your password in the code.

The defaults are database `arca_dev`, user `arca_app`, host `127.0.0.1`, port `3306`.
A `.env` file is not loaded automatically.

## 6. Create tables

The clone must include `accounts/migrations/0001_initial.py`.
If it is missing, ask the model author to generate and commit it first.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
```

`check` validates settings; `--plan` previews changes; `migrate` applies them to your local database.
Use the committed migrations. Do not run `makemigrations` just to set up your clone.

## 7. Create a local admin (optional)

If you want to use Django's admin page:

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

Follow the username, email, and password prompts. `createsuperuser` creates an application administrator
in your local database, not a MySQL account. Choose your own password; this login is not shared through Git.
You only need to do this once per local database.

## 8. Run Django

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

`runserver` starts the local development server.
Open [127.0.0.1:8000](http://127.0.0.1:8000/). Stop with **Ctrl+C**.
To manage users, open [127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/) and use your local admin login.

## Next time

Open PowerShell in the project folder, ensure MySQL is running, repeat Step 5, then run the server.
After pulling updates, reinstall requirements if changed and apply any new migrations.

Commit code, migrations, and `requirements.txt`—not passwords, `.venv`, or local databases.

[Django docs](https://docs.djangoproject.com/en/6.1/) · [Migrations guide](https://docs.djangoproject.com/en/6.1/topics/migrations/)
