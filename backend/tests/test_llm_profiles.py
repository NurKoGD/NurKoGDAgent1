import pytest

from backend.llm_profiles import (
    LLMProfile,
    MemorySecretStore,
    KeyringSecretStore,
    SecretStoreUnavailable,
    provider_preset,
)
from backend.llm import probe_profile


def test_profile_validates_openai_compatible_fields():
    profile = LLMProfile.new(
        name="OpenAI 小模型",
        provider="openai",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
    )

    assert profile.provider == "openai"
    assert profile.base_url == "https://api.openai.com/v1"
    assert profile.is_env_default is False


def test_provider_presets_fill_only_default_url_and_model():
    preset = provider_preset("deepseek")

    assert preset.base_url == "https://api.deepseek.com"
    assert preset.model == "deepseek-chat"
    assert provider_preset("custom").base_url == ""


def test_secret_store_never_returns_secret_in_profile_metadata():
    secrets = MemorySecretStore()
    profile = LLMProfile.new(
        name="测试",
        provider="custom",
        base_url="https://example.test/v1",
        model="m",
    )
    secrets.put(profile.credential_ref, "secret-key")

    public = profile.public_dict(has_api_key=secrets.has(profile.credential_ref))

    assert public["has_api_key"] is True
    assert "api_key" not in public
    assert "secret-key" not in str(public)


def test_snapshot_copies_connection_fields_without_exposing_key():
    profile = LLMProfile.new(
        name="测试",
        provider="custom",
        base_url="https://example.test/v1",
        model="m",
    )

    snapshot = profile.snapshot()

    assert snapshot.profile_id == profile.id
    assert snapshot.base_url == profile.base_url
    assert not hasattr(snapshot, "api_key")


def test_profile_rejects_invalid_url_and_empty_fields():
    with pytest.raises(ValueError, match="name"):
        LLMProfile.new(
            name=" ", provider="custom", base_url="https://example.test/v1", model="m"
        )

    with pytest.raises(ValueError, match="base_url"):
        LLMProfile.new(name="测试", provider="custom", base_url="example.test", model="m")

    with pytest.raises(ValueError, match="model"):
        LLMProfile.new(
            name="测试", provider="custom", base_url="https://example.test/v1", model=" "
        )


def test_probe_reports_text_only_when_tool_calls_are_missing():
    class TextOnlyClient:
        def chat(self, messages, tools=None):
            from backend.llm import Reply

            return Reply(content="ok", tool_calls=[])

    result = probe_profile(TextOnlyClient())

    assert result.status == "text_ok"
    assert result.text_compatible is True
    assert result.tools_compatible is False


def test_probe_reports_tools_ok_for_openai_style_tool_call():
    class ToolClient:
        def chat(self, messages, tools=None):
            from backend.llm import Reply, ToolCall

            if tools:
                return Reply(
                    content=None,
                    tool_calls=[ToolCall(id="probe", name="probe", args={})],
                )
            return Reply(content="ok", tool_calls=[])

    result = probe_profile(ToolClient())

    assert result.status == "tools_ok"
    assert result.tools_compatible is True


def test_probe_hides_provider_exception_details():
    class BrokenClient:
        def chat(self, messages, tools=None):
            raise RuntimeError("Authorization: Bearer secret-key")

    result = probe_profile(BrokenClient())

    assert result.status == "failed"
    assert result.message == "连接失败，请检查地址、模型名或 API Key"
    assert "secret-key" not in result.message


def test_missing_keyring_is_reported_when_secret_store_is_used(monkeypatch):
    monkeypatch.setattr("backend.llm_profiles.keyring", None)
    monkeypatch.setattr(
        "backend.llm_profiles.importlib.import_module",
        lambda name: (_ for _ in ()).throw(ImportError(name)),
    )

    with pytest.raises(SecretStoreUnavailable, match="系统凭据存储不可用"):
        KeyringSecretStore().get("llm-profile:test")
