"""模型服务 API Key 的加密存储、目标校验与主动连接测试。"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

try:
    from cryptography.fernet import Fernet as _Fernet, InvalidToken
except ModuleNotFoundError:  # local fallback image without the optional wheel cache
    _Fernet = None

    class InvalidToken(ValueError):
        pass


class _OpenSSLFernet:
    """Fernet-compatible fallback backed by the system OpenSSL binary."""

    def __init__(self, raw_key: str):
        try:
            key = base64.urlsafe_b64decode(raw_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError, binascii.Error):
            raise ValueError("invalid Fernet key") from None
        if len(key) != 32:
            raise ValueError("invalid Fernet key")
        self._signing_key = key[:16]
        self._encryption_key = key[16:]

    @staticmethod
    def _openssl(data: bytes, key: bytes, iv: bytes, decrypt: bool) -> bytes:
        command = ["openssl", "enc", "-aes-128-cbc", "-nosalt", "-K", key.hex(), "-iv", iv.hex()]
        if decrypt:
            command.append("-d")
        result = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
        if result.returncode != 0:
            raise InvalidToken
        return result.stdout

    def encrypt(self, data: bytes) -> bytes:
        header = b"\x80" + int(time.time()).to_bytes(8, "big")
        iv = secrets.token_bytes(16)
        encrypted = self._openssl(data, self._encryption_key, iv, False)
        body = header + iv + encrypted
        return base64.urlsafe_b64encode(body + hmac.new(self._signing_key, body, hashlib.sha256).digest())

    def decrypt(self, token: bytes, ttl=None) -> bytes:
        try:
            raw = base64.urlsafe_b64decode(token)
        except (ValueError, binascii.Error):
            raise InvalidToken from None
        if len(raw) < 57 or raw[0] != 0x80:
            raise InvalidToken
        body, signature = raw[:-32], raw[-32:]
        if not hmac.compare_digest(signature, hmac.new(self._signing_key, body, hashlib.sha256).digest()):
            raise InvalidToken
        if ttl is not None and int(time.time()) - int.from_bytes(raw[1:9], "big") > ttl:
            raise InvalidToken
        try:
            return self._openssl(raw[25:-32], self._encryption_key, raw[9:25], True)
        except (OSError, ValueError):
            raise InvalidToken from None


class ModelApiSecurityError(ValueError):
    """用户可修复的配置或目标错误。"""


class ModelApiUnavailableError(RuntimeError):
    """部署密钥缺失或已保存密文无法解密。"""


_DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
}
_ALLOWED_PROVIDERS = {"openai", "deepseek", "openai_compatible"}


def build_fernet(raw_key: str | None):
    """从部署环境创建 Fernet；不接受代码内置或自动生成的密钥。"""

    if not raw_key:
        raise ModelApiUnavailableError("模型 API 加密密钥未配置")
    try:
        return _Fernet(raw_key.encode("ascii")) if _Fernet is not None else _OpenSSLFernet(raw_key)
    except (ValueError, UnicodeEncodeError):
        raise ModelApiUnavailableError("模型 API 加密密钥不可用") from None


def validate_provider(provider: str) -> str:
    value = provider.strip().casefold()
    if value not in _ALLOWED_PROVIDERS:
        raise ModelApiSecurityError("不支持的模型服务商")
    return value


def normalize_base_url(provider: str, base_url: str | None) -> str | None:
    provider = validate_provider(provider)
    value = base_url.strip() if isinstance(base_url, str) else None
    if provider != "openai_compatible":
        if value:
            raise ModelApiSecurityError("该服务商不接受自定义地址")
        return None
    if not value:
        raise ModelApiSecurityError("自定义兼容接口必须提供 HTTPS 地址")
    _validate_public_https_url(value)
    return value.rstrip("/")


def request_base_url(provider: str, base_url: str | None) -> str:
    provider = validate_provider(provider)
    normalized = normalize_base_url(provider, base_url)
    return normalized or _DEFAULT_BASE_URLS[provider]


def encrypt_key(fernet, api_key: str) -> str:
    value = api_key.strip()
    if not value or len(value) > 4096:
        raise ModelApiSecurityError("API Key 不能为空且长度不能超过 4096")
    return fernet.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_key(fernet, ciphertext: str) -> str:
    try:
        return fernet.decrypt(ciphertext.encode("ascii"), ttl=None).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError):
        raise ModelApiUnavailableError("已保存的模型 API 配置不可用") from None


def mask_key(api_key: str) -> str:
    """只返回不可逆显示摘要，不返回密文或完整 Key。"""

    tail = api_key[-4:] if len(api_key) >= 4 else ""
    return f"••••••••{tail}"


def _validate_public_https_url(value: str) -> None:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ModelApiSecurityError("自定义地址必须是无认证信息的 HTTPS URL")
    if parsed.fragment:
        raise ModelApiSecurityError("自定义地址不能包含 fragment")
    host = parsed.hostname.rstrip(".").casefold()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ModelApiSecurityError("自定义地址不能指向本机或本地域名")
    try:
        port = parsed.port or 443
    except ValueError:
        raise ModelApiSecurityError("自定义地址端口无效") from None
    try:
        addresses = {
            info[4][0]
            for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        }
    except OSError:
        raise ModelApiSecurityError("无法解析自定义地址") from None
    if not addresses:
        raise ModelApiSecurityError("无法解析自定义地址")
    for raw in addresses:
        address = ipaddress.ip_address(raw)
        if (
            address.is_loopback
            or address.is_private
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
            or address in ipaddress.ip_network("169.254.0.0/16")
            or address in ipaddress.ip_network("100.64.0.0/10")
            or address in ipaddress.ip_network("198.18.0.0/15")
        ):
            raise ModelApiSecurityError("自定义地址不能指向内网、链路本地或保留地址")


def test_connection(provider: str, base_url: str | None, api_key: str) -> tuple[bool, str]:
    """只在用户主动调用测试接口时访问上游模型服务。"""

    url = request_base_url(provider, base_url).rstrip("/") + "/models"
    if provider == "openai_compatible":
        _validate_public_https_url(url.rsplit("/models", 1)[0])
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key.strip()}",
            "User-Agent": "szumiee-service-api/0.1",
        },
        method="GET",
    )

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        opener = build_opener(_NoRedirect())
        with opener.open(request, timeout=5) as response:
            response.read(65536)
            if 200 <= response.status < 300:
                return True, "连接测试成功"
            return False, "模型服务返回不可用状态"
    except HTTPError as error:
        if error.code in {301, 302, 303, 307, 308}:
            return False, "模型服务不允许重定向"
        if error.code in {401, 403}:
            return False, "API Key 验证失败"
        if error.code == 404:
            return False, "模型服务接口不存在"
        return False, "模型服务暂不可用"
    except (TimeoutError, socket.timeout):
        return False, "连接模型服务超时"
    except (URLError, OSError, ValueError, json.JSONDecodeError):
        return False, "无法连接模型服务"


def compare_target(provider_a: str | None, base_a: str | None, provider_b: str, base_b: str | None) -> bool:
    """按服务商和规范化地址判断保存的 Key 是否可复用。"""

    try:
        return provider_a == provider_b and normalize_base_url(provider_b, base_a) == normalize_base_url(provider_b, base_b)
    except ModelApiSecurityError:
        return False


__all__ = [
    "ModelApiSecurityError",
    "ModelApiUnavailableError",
    "build_fernet",
    "compare_target",
    "decrypt_key",
    "encrypt_key",
    "mask_key",
    "normalize_base_url",
    "request_base_url",
    "test_connection",
    "validate_provider",
]
