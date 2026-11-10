"""Run tests on a disposable, socket-only MySQL instance (Linux).

Uses no local MySQL config, credentials or application database. Requires
mysqld on PATH and the backend's virtual environment. All server data lives
under a fresh private temporary directory and is removed when the server stops.
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import MySQLdb


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbosity", type=int, choices=range(4), default=1)
    arguments = parser.parse_args()
    executable = which("mysqld")
    if executable is None:
        raise SystemExit("Install MySQL Server so mysqld is available on PATH.")
    checkout = Path(__file__).resolve().parent.parent
    with TemporaryDirectory(prefix="arca-mysql-tests-") as directory:
        root = Path(directory)
        log = root / "server.log"
        socket = root / "mysql.sock"
        common = [
            executable,
            "--no-defaults",
            f"--datadir={root / 'data'}",
            f"--log-error={log}",
            "--innodb-buffer-pool-size=64M",
            "--innodb-redo-log-capacity=32M",
        ]
        print(
            "Initializing an isolated MySQL test instance (networking disabled)...",
            flush=True,
        )
        initialized = subprocess.run(
            [*common, "--initialize-insecure"],
            check=False,
            capture_output=True,
            text=True,
        )
        if initialized.returncode:
            print(initialized.stderr)
            if log.exists():
                print(log.read_text()[-5000:])
            return initialized.returncode

        process = subprocess.Popen(
            [
                *common,
                "--skip-networking",
                "--mysqlx=OFF",
                "--skip-log-bin",
                f"--socket={socket}",
                f"--pid-file={root / 'server.pid'}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    connection = MySQLdb.connect(user="root", unix_socket=str(socket))
                    break
                except MySQLdb.Error:
                    if process.poll() is not None or time.monotonic() >= deadline:
                        print(log.read_text()[-5000:])
                        raise
                    time.sleep(0.1)
            with connection.cursor() as cursor:
                cursor.execute("SELECT VERSION()")
                print("Isolated MySQL:", cursor.fetchone()[0], flush=True)
                cursor.execute(
                    "CREATE DATABASE arca_isolated_tests CHARACTER SET utf8mb4"
                )
            connection.close()
            environment = os.environ.copy()
            environment["ARCA_TEST_MYSQL_SOCKET"] = str(socket)
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "manage.py",
                    "test",
                    "accounts",
                    "dashboard",
                    "files",
                    "quotas",
                    "storage",
                    "versions",
                    "--settings=config.test_settings",
                    "--noinput",
                    f"--verbosity={arguments.verbosity}",
                ],
                check=False,
                cwd=checkout,
                env=environment,
            )
            return result.returncode
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            print("Isolated MySQL stopped; temporary data is removed.", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
