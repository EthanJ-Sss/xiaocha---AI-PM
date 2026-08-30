"""Tests for the @all relevance check feature in the Feishu adapter."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from tests.gateway.feishu_helpers import make_adapter_skeleton


# ---------------------------------------------------------------------------
# Settings loading
# ---------------------------------------------------------------------------


def test_at_all_relevance_check_defaults_to_false(monkeypatch):
    from gateway.platforms.feishu import FeishuAdapter

    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.delenv("FEISHU_AT_ALL_RELEVANCE_CHECK", raising=False)

    settings = FeishuAdapter._load_settings(extra={})
    assert settings.at_all_relevance_check is False


def test_at_all_relevance_check_env_override(monkeypatch):
    from gateway.platforms.feishu import FeishuAdapter

    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("FEISHU_AT_ALL_RELEVANCE_CHECK", "true")

    settings = FeishuAdapter._load_settings(extra={})
    assert settings.at_all_relevance_check is True


def test_at_all_relevance_check_extra_override(monkeypatch):
    from gateway.platforms.feishu import FeishuAdapter

    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.delenv("FEISHU_AT_ALL_RELEVANCE_CHECK", raising=False)

    settings = FeishuAdapter._load_settings(extra={"at_all_relevance_check": True})
    assert settings.at_all_relevance_check is True


def test_at_all_relevance_check_per_group_override(monkeypatch):
    from gateway.platforms.feishu import FeishuAdapter

    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.delenv("FEISHU_AT_ALL_RELEVANCE_CHECK", raising=False)

    settings = FeishuAdapter._load_settings(extra={
        "group_rules": {
            "oc_group1": {
                "policy": "open",
                "at_all_relevance_check": True,
            },
        },
    })
    rule = settings.group_rules["oc_group1"]
    assert rule.at_all_relevance_check is True


def test_at_all_relevance_check_per_group_inherits_global():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    assert adapter._at_all_relevance_check_for("oc_unknown") is True


def test_at_all_relevance_check_per_group_override_resolution():
    from gateway.platforms.feishu import FeishuGroupRule

    adapter = make_adapter_skeleton(at_all_relevance_check=False)
    adapter._group_rules = {
        "oc_enabled": FeishuGroupRule(policy="open", at_all_relevance_check=True),
        "oc_disabled": FeishuGroupRule(policy="open", at_all_relevance_check=False),
        "oc_inherit": FeishuGroupRule(policy="open"),
    }
    assert adapter._at_all_relevance_check_for("oc_enabled") is True
    assert adapter._at_all_relevance_check_for("oc_disabled") is False
    assert adapter._at_all_relevance_check_for("oc_inherit") is False


# ---------------------------------------------------------------------------
# @all-only detection
# ---------------------------------------------------------------------------


def test_is_at_all_only_with_at_all_no_direct_mention():
    adapter = make_adapter_skeleton(bot_open_id="ou_bot")
    message = SimpleNamespace(
        content='{"text":"@_all please check"}',
        mentions=[],
        message_type="text",
    )
    assert adapter._is_at_all_only(message) is True


def test_is_at_all_only_with_direct_mention():
    adapter = make_adapter_skeleton(bot_open_id="ou_bot")
    bot_mention = SimpleNamespace(
        key="@_user_1",
        id=SimpleNamespace(open_id="ou_bot", user_id=None),
        name="Bot",
    )
    message = SimpleNamespace(
        content='{"text":"@_all @_user_1 hello"}',
        mentions=[bot_mention],
        message_type="text",
    )
    assert adapter._is_at_all_only(message) is False


def test_is_at_all_only_without_at_all():
    adapter = make_adapter_skeleton(bot_open_id="ou_bot")
    message = SimpleNamespace(
        content='{"text":"hello world"}',
        mentions=[],
        message_type="text",
    )
    assert adapter._is_at_all_only(message) is False


# ---------------------------------------------------------------------------
# Relevance check (mocked LLM)
# ---------------------------------------------------------------------------


def _make_llm_response(content: str) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
    )


@pytest.mark.asyncio
async def test_relevance_check_relevant_returns_true():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    with patch("agent.auxiliary_client.async_call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _make_llm_response("YES")
        result = await adapter._check_at_all_relevance("project progress update", "oc_1")
    assert result is True
    mock_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_relevance_check_irrelevant_returns_false():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    with patch("agent.auxiliary_client.async_call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _make_llm_response("NO")
        result = await adapter._check_at_all_relevance("lunch menu tomorrow", "oc_1")
    assert result is False


@pytest.mark.asyncio
async def test_relevance_check_llm_failure_fails_open():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    with patch("agent.auxiliary_client.async_call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = RuntimeError("LLM unavailable")
        result = await adapter._check_at_all_relevance("some message", "oc_1")
    assert result is True


@pytest.mark.asyncio
async def test_relevance_check_timeout_fails_open():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    with patch("agent.auxiliary_client.async_call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = asyncio.TimeoutError()
        result = await adapter._check_at_all_relevance("some message", "oc_1")
    assert result is True


@pytest.mark.asyncio
async def test_relevance_check_empty_response_fails_open():
    adapter = make_adapter_skeleton(at_all_relevance_check=True)
    with patch("agent.auxiliary_client.async_call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = SimpleNamespace(choices=[])
        result = await adapter._check_at_all_relevance("some message", "oc_1")
    assert result is False


# ---------------------------------------------------------------------------
# Persona summary
# ---------------------------------------------------------------------------


def test_get_persona_summary_fallback_empty():
    from gateway.platforms.feishu import FeishuAdapter

    with patch("hermes_constants.get_hermes_home", side_effect=ImportError):
        result = FeishuAdapter._get_persona_summary()
    assert result == ""
