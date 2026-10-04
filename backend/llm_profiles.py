"""本机个人模型配置的领域对象与凭据边界。

配置元数据可以进入 SQLite 和前端；API Key 只能通过 SecretStore 读取，
这样配置列表、事件流和运行快照都不会意外携带密钥。
"""
from __future__ import annotations

import os
import uuid
import importlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from urllib.parse import urlsplit

keyring = None


KEYRING_SERVICE = "NurKoGDAgent1"
ENV_PROFILE_ID = "env-default"


def _keyring_module():
    """按需加载 keyring；旧版 .env 模式启动时不应被可选依赖阻断。"""
    global keyring
    if keyring is None:
        try:
            keyring = importlib.import_module("keyring")
        except ImportError as exc:
            raise SecretStoreUnavailable(
                "系统凭据存储不可用，请安装 backend/requirements.txt 中的 keyring"
            ) from exc
    return keyring


class SecretStoreUnavailable(RuntimeError):
    """操作系统凭据存储不可用，且不会降级为明文存储。"""


class MissingAPIKey(RuntimeError):
    """模型配置没有可用的 API Key。"""


class SecretStore(Protocol):
    def get(self, reference: str) -> str | None: ...

    def put(self, reference: str, value: str) -> None: ...

    def delete(self, reference: str) -> None: ...

    def has(self, reference: str) -> bool: ...


class KeyringSecretStore:
    """把密钥交给当前操作系统的凭据管理器。"""

    def get(self, reference: str) -> str | None:
        try:
            return _keyring_module().get_password(KEYRING_SERVICE, reference)
        except Exception as exc:  # pragma: no cover - depends on host keyring
            raise SecretStoreUnavailable("系统凭据存储不可用") from exc

    def put(self, reference: str, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("api_key must be a non-empty string")
        try:
            _keyring_module().set_password(KEYRING_SERVICE, reference, value)
        except Exception as exc:  # pragma: no cover - depends on host keyring
            raise SecretStoreUnavailable("系统凭据存储不可用，未保存密钥") from exc

    def delete(self, reference: str) -> None:
        try:
            module = _keyring_module()
            module.delete_password(KEYRING_SERVICE, reference)
        except Exception as exc:
            module = keyring
            if module is not None and isinstance(
                exc, getattr(module.errors, "PasswordDeleteError", ())
            ):
                return
            if isinstance(exc, SecretStoreUnavailable):
                raise
            raise SecretStoreUnavailable("系统凭据存储不可用") from exc

    def has(self, reference: str) -> bool:
        return self.get(reference) is not None


class MemorySecretStore:
    """测试和本机服务夹具使用的内存凭据存储。"""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, reference: str) -> str | None:
        return self.values.get(reference)

    def put(self, reference: str, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("api_key must be a non-empty string")
        self.values[reference] = value

    def delete(self, reference: str) -> None:
        self.values.pop(reference, None)

    def has(self, reference: str) -> bool:
        return reference in self.values


@dataclass(frozen=True)
class ProviderPreset:
    provider: str
    label: str
    base_url: str
    model: str


_PRESETS = {
    "deepseek": ProviderPreset(
        provider="deepseek",
        label="DeepSeek",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
    ),
    "openai": ProviderPreset(
        provider="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
    ),
    "openrouter": ProviderPreset(
        provider="openrouter",
        label="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        model="openai/gpt-4o-mini",
    ),
    "qwen": ProviderPreset(
        provider="qwen",
        label="通义千问兼容接口",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="qwen-plus",
    ),
    "custom": ProviderPreset(
        provider="custom", label="自定义", base_url="", model=""
    ),
}


def provider_preset(provider: str) -> ProviderPreset:
    try:
        return _PRESETS[provider]
    except KeyError as exc:
        raise ValueError(f"unsupported provider: {provider}") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_text(value: str, field_name: str, max_length: int = 120) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"{field_name} is too long")
    return value


def _validate_url(value: str) -> str:
    value = _validate_text(value, "base_url", 500).rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url must be a complete http or https URL")
    return value


@dataclass
class LLMProfile:
    id: str
    name: str
    provider: str
    base_url: str
    model: str
    credential_ref: str | None
    source: str = "user"
    is_active: bool = False
    last_test_status: str | None = None
    last_test_message: str | None = None
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    @property
    def is_env_default(self) -> bool:
        return self.source == "env"

    @classmethod
    def new(cls, *, name: str, provider: str, base_url: str, model: str) -> "LLMProfile":
        provider_preset(provider)
        profile_id = uuid.uuid4().hex
        return cls(
            id=profile_id,
            name=_validate_text(name, "name"),
            provider=provider,
            base_url=_validate_url(base_url),
            model=_validate_text(model, "model"),
            credential_ref=f"llm-profile:{profile_id}",
        )

    @classmethod
    def environment_default(cls) -> "LLMProfile":
        base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        return cls(
            id=ENV_PROFILE_ID,
            name="环境变量默认模型",
            provider="deepseek",
            base_url=_validate_url(base_url),
            model=_validate_text(model, "model"),
            credential_ref=None,
            source="env",
            is_active=True,
            last_test_status=None,
        )

    def snapshot(self) -> "LLMProfileSnapshot":
        return LLMProfileSnapshot(
            profile_id=self.id,
            provider=self.provider,
            base_url=self.base_url,
            model=self.model,
            credential_ref=self.credential_ref,
            source=self.source,
        )

    def public_dict(self, *, has_api_key: bool = False) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "has_api_key": has_api_key,
            "source": self.source,
            "is_env_default": self.is_env_default,
            "is_active": self.is_active,
            "last_test_status": self.last_test_status,
            "last_test_message": self.last_test_message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class LLMProfileSnapshot:
    profile_id: str
    provider: str
    base_url: str
    model: str
    credential_ref: str | None
    source: str


def secret_for_snapshot(snapshot: LLMProfileSnapshot, secrets: SecretStore) -> str:
    if snapshot.source == "env":
        value = os.environ.get("DEEPSEEK_API_KEY")
    elif snapshot.credential_ref:
        value = secrets.get(snapshot.credential_ref)
    else:
        value = None
    if not value:
        raise MissingAPIKey("该模型配置没有 API Key")
    return value
