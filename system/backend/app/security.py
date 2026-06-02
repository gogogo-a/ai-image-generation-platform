from pathlib import Path
import base64
import hashlib
import hmac
import os
import secrets

from cryptography.fernet import Fernet


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_ROOT / "data"
SECRET_FILE = DATA_DIR / "secret.key"


def _load_secret() -> bytes:
    env_secret = os.getenv("APP_SECRET_KEY")
    if env_secret:
        return env_secret.encode("utf-8")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        return SECRET_FILE.read_bytes()

    secret = Fernet.generate_key()
    SECRET_FILE.write_bytes(secret)
    return secret


def encrypt_value(value: str) -> str:
    return Fernet(_load_secret()).encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_value(value: str) -> str:
    return Fernet(_load_secret()).decrypt(value.encode("utf-8")).decode("utf-8")


def mask_key(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 12:
        return value[:3] + "****"
    return f"{value[:7]}****{value[-4:]}"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260000)
    return "pbkdf2_sha256$260000$%s$%s" % (
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds, salt_b64, digest_b64 = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def make_token() -> str:
    return secrets.token_urlsafe(48)
