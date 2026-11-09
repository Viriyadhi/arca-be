# ARCA Backend – Database Setup

## 1. Install dependencies

Install the environment-variable loader:

```bash
pip install python-dotenv
```

## 2. Create your local `.env` file

Create a `.env` file in the project root (same directory as `manage.py`).

```env
MYSQL_HOST=100.95.104.3
MYSQL_PORT=3306
MYSQL_DATABASE=arca_dev
MYSQL_USER=arca_app
MYSQL_PASSWORD=your_mysql_password
```

Replace `your_mysql_password` with your assigned MySQL password.

**Each developer must create their own `.env` file. Do not share database passwords.**

## 3. Configure Django

At the top of `config/settings.py`, ensure the following is present:

```python
from dotenv import load_dotenv

load_dotenv()
```

The database configuration should read credentials from environment variables.

## 4. Protect credentials

Make sure `.env` is included in `.gitignore`:

```gitignore
.env
```

**Never commit `.env` or database passwords to GitHub.**

## 5. Verify your connection

Open a terminal in the project directory and run:

```bash
python manage.py check
python manage.py migrate
```

If Django reports no configuration errors, your environment variables are loading correctly.

If a MySQL connection error appears, check your Tailscale connection, database credentials, and MySQL permissions.

---

**Important:** The `.env` file is local to each developer's machine. It should not be committed or uploaded to the repository.
