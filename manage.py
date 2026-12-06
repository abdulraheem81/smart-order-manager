"""Admin CLI.

  python manage.py reset-password <username>   # set a new password (prompted)
  python manage.py backup <file.db>            # consistent online backup of the database
"""
import getpass
import sqlite3
import sys

from werkzeug.security import generate_password_hash

from app import create_app
from app.views.auth import validate_password


def main(argv):
    if len(argv) < 2 or argv[0] not in ("reset-password", "backup"):
        print(__doc__)
        return 1
    app = create_app()
    db_path = app.config["DATABASE"]
    if argv[0] == "backup":
        src, dst = sqlite3.connect(db_path), sqlite3.connect(argv[1])
        src.backup(dst)
        dst.close(); src.close()
        print(f"Backup written to {argv[1]}")
        return 0
    pw = getpass.getpass("New password: ")
    if err := validate_password(pw, getpass.getpass("Confirm: ")):
        print(err); return 1
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "UPDATE users SET password_hash = ?, session_version = session_version + 1, is_active = 1 "
        "WHERE username = ? COLLATE NOCASE", (generate_password_hash(pw), argv[1]))
    conn.commit()
    print("Password updated." if cur.rowcount else "User not found.")
    return 0 if cur.rowcount else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
