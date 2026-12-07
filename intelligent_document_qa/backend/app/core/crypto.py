"""敏感配置（如在线模型 API Key）的对称加密，密钥由 SECRET_KEY 派生。"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str | None) -> str | None:
    """解密失败（例如 SECRET_KEY 已更换）返回 None，由调用方提示重新填写。"""
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def mask_secret(plain: str | None) -> str | None:
    if not plain:
        return None
    return "****" + plain[-4:] if len(plain) > 8 else "****"
