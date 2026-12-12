from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class CredentialEncryptionError(ValueError):
    """Raised when per-agent secret encryption/decryption cannot proceed safely."""


def _get_fernet() -> Fernet:
    key = get_settings().agentscope_encryption_key.strip()
    if not key:
        raise CredentialEncryptionError(
            "Direct API key storage requires AGENTSCOPE_ENCRYPTION_KEY in the backend environment. "
            "Alternatively, select a configured environment variable reference."
        )
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise CredentialEncryptionError(
            "AGENTSCOPE_ENCRYPTION_KEY is invalid. Provide a valid Fernet key."
        ) from exc


def encrypt_secret(plaintext: str) -> str:
    if not plaintext or not plaintext.strip():
        raise CredentialEncryptionError("Secret value cannot be empty.")
    fernet = _get_fernet()
    return fernet.encrypt(plaintext.strip().encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        raise CredentialEncryptionError("No encrypted secret stored.")
    fernet = _get_fernet()
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise CredentialEncryptionError("Stored credential could not be decrypted.") from exc
