import base64
import getpass
import hashlib
import os
import secrets
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"


def encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def main():
    password = getpass.getpass("ตั้งรหัสผ่านแอดมิน: ")
    confirmation = getpass.getpass("ยืนยันรหัสผ่าน: ")
    if not password:
        raise SystemExit("รหัสผ่านต้องไม่ว่าง")
    if password != confirmation:
        raise SystemExit("รหัสผ่านทั้งสองครั้งไม่ตรงกัน")

    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=32768,
        r=8,
        p=1,
        dklen=32,
        maxmem=128 * 1024 * 1024,
    )
    password_hash = f"$scrypt$32768$8$1${encode(salt)}${encode(derived)}"

    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    updated = []
    found = False
    for line in lines:
        if line.startswith("ADMIN_PASSWORD_HASH="):
            updated.append(f"ADMIN_PASSWORD_HASH={password_hash}")
            found = True
        else:
            updated.append(line)
    if not found:
        updated.append(f"ADMIN_PASSWORD_HASH={password_hash}")

    descriptor, temporary_name = tempfile.mkstemp(prefix=".env-", dir=ROOT, text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as env_file:
            env_file.write("\n".join(updated) + "\n")
        os.replace(temporary_name, ENV_FILE)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
    print("บันทึกรหัสแอดมินแบบ salted hash ใน .env แล้ว")


if __name__ == "__main__":
    main()
