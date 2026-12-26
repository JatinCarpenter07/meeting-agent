from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class EncryptionError(RuntimeError):
    pass


def _fernet() -> Fernet:
    try:
        return Fernet(get_settings().fernet_key.encode("utf-8"))
    except ValueError as e:
        raise EncryptionError("FERNET_KEY is not a valid Fernet key.") from e


def encrypt_token(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_token(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as e:  # wrong key or damaged data
        raise EncryptionError("Stored token could not be decrypted.") from e