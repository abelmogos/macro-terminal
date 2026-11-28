import json
from unittest.mock import Mock

import pytest
import requests

from macro_terminal.research_ai import AIConfig, AIError, select_commentary, validate_selection

OPTIONS = {
    "slowing": "The headline growth rate decelerated relative to the preceding period.",
    "components": "Check the contribution figures for the composition of the change.",
    "watch": "Monitor upcoming inflation and labor releases for confirmation.",
    "risks": "The next estimate could revise the headline reading.",
}


def mock_provider(monkeypatch, payload, status=200):
    post = Mock(return_value=Mock(status_code=status, json=Mock(return_value=payload)))
    monkeypatch.setattr("macro_terminal.research_ai.requests.post", post)
    return post


def openai_result(content, finish="stop"):
    return {"choices": [{"finish_reason": finish, "message": {"content": content}}]}


def test_disabled_configuration_requires_no_key(monkeypatch):
    monkeypatch.delenv("MACRO_RESEARCH_PROVIDER", raising=False)
    assert AIConfig.from_env() is None
    monkeypatch.setenv("MACRO_RESEARCH_PROVIDER", "off")
    assert AIConfig.from_env() is None


def test_config_requires_model_and_key_and_hides_key(monkeypatch):
    monkeypatch.setenv("MACRO_RESEARCH_PROVIDER", " OPENAI ")
    monkeypatch.delenv("MACRO_RESEARCH_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(AIError, match="MACRO_RESEARCH_MODEL"):
        AIConfig.from_env()
    monkeypatch.setenv("MACRO_RESEARCH_MODEL", "gpt-example")
    with pytest.raises(AIError, match="API key"):
        AIConfig.from_env()
    monkeypatch.setenv("OPENAI_API_KEY", "secret-placeholder")
    config = AIConfig.from_env()
    assert config.provider == "openai"
    assert config.model == "gpt-example"
    assert "secret-placeholder" not in repr(config)


@pytest.mark.parametrize("url", [
    "http://provider.example/v1",
    "https://user:password@provider.example/v1",
    "https://provider.example/v1?key=secret",
    "https://provider.example/v1#fragment",
])
def test_openai_compatible_base_must_keep_credentials_out_of_url(url):
    with pytest.raises(AIError, match="OPENAI_BASE_URL") as failure:
        AIConfig("openai", "model", "secret-placeholder", url)
    assert "secret" not in str(failure.value)


def test_openai_compatible_provider_passes_facts_and_accepts_approved_ids(monkeypatch):
    post = mock_provider(monkeypatch, openai_result('{"selected":["watch","slowing"]}'))
    config = AIConfig("openai", "model", "secret-placeholder", "https://provider.example/v1/")
    assert select_commentary(config, {"actual": 1.2}, OPTIONS) == ["watch", "slowing"]
    args, kwargs = post.call_args
    assert args == ("https://provider.example/v1/chat/completions",)
    assert kwargs["allow_redirects"] is False
    assert kwargs["headers"] == {"Authorization": "Bearer secret-placeholder"}
    assert json.loads(kwargs["json"]["messages"][1]["content"]) == {
        "facts": {"actual": 1.2}, "options": OPTIONS,
    }


def test_anthropic_provider_maps_response_to_the_same_selection_contract(monkeypatch):
    post = mock_provider(monkeypatch, {
        "stop_reason": "end_turn",
        "content": [{"type": "text", "text": '{"selected":["components"]}'}],
    })
    config = AIConfig("anthropic", "claude-example", "secret-placeholder")
    assert select_commentary(config, {"actual": 1.2}, OPTIONS) == ["components"]
    args, kwargs = post.call_args
    assert args == ("https://api.anthropic.com/v1/messages",)
    assert kwargs["headers"]["x-api-key"] == "secret-placeholder"
    assert "system" in kwargs["json"]
    assert kwargs["allow_redirects"] is False


@pytest.mark.parametrize("selection", [
    [],
    ["slowing", "slowing"],
    ["slowing", "components", "watch", "risks"],
    ["unverified market reaction"],
    [1],
    {"selected": ["slowing"]},
])
def test_manual_selection_requires_exact_unique_option_ids(selection):
    with pytest.raises(AIError):
        validate_selection(selection, OPTIONS)


@pytest.mark.parametrize("response", [
    'Analysis: {"selected":["slowing"]}',
    '{"selected":["slowing"],"forecast":"Rates will fall 5%"}',
    '{"selected":["invented forecast"]}',
    '{"selected":["slowing"],"selected":["watch"]}',
    '["slowing"]',
])
def test_provider_prose_and_unapproved_claims_are_rejected(monkeypatch, response):
    mock_provider(monkeypatch, openai_result(response))
    with pytest.raises(AIError) as failure:
        select_commentary(AIConfig("openai", "model", "key"), {"actual": 1.2}, OPTIONS)
    assert response not in str(failure.value)


def test_provider_failure_omits_body_exception_content_and_credentials(monkeypatch):
    post = mock_provider(monkeypatch, {}, status=401)
    config = AIConfig("openai", "model", "secret-placeholder")
    with pytest.raises(AIError, match="HTTP 401") as failure:
        select_commentary(config, {}, OPTIONS)
    assert "secret-placeholder" not in str(failure.value)
    post.side_effect = requests.Timeout("sensitive proxy configuration")
    with pytest.raises(AIError, match="request or response") as failure:
        select_commentary(config, {}, OPTIONS)
    assert "sensitive proxy" not in str(failure.value)


def test_unfinished_provider_response_is_rejected(monkeypatch):
    mock_provider(monkeypatch, openai_result('{"selected":["watch"]}', finish="length"))
    with pytest.raises(AIError, match="did not finish"):
        select_commentary(AIConfig("openai", "model", "key"), {}, OPTIONS)
