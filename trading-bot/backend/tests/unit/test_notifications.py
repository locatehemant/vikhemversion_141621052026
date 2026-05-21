"""
Unit tests for app.core.notifications — Telegram alert helper.
All HTTP calls are mocked to avoid real network requests.
"""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.notifications import notify


class TestNotifyNoOp:
    async def test_no_op_when_token_missing(self):
        """notify() is a silent no-op when TELEGRAM_BOT_TOKEN is not configured."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = ""
            settings.telegram_chat_id = "12345"
            mock_settings.return_value = settings

            # Should not raise and should not call httpx
            with patch("httpx.AsyncClient") as mock_client_cls:
                await notify("test message")
                mock_client_cls.assert_not_called()

    async def test_no_op_when_chat_id_missing(self):
        """notify() is a silent no-op when TELEGRAM_CHAT_ID is not configured."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "sometoken"
            settings.telegram_chat_id = ""
            mock_settings.return_value = settings

            with patch("httpx.AsyncClient") as mock_client_cls:
                await notify("test message")
                mock_client_cls.assert_not_called()


class TestNotifySend:
    async def test_sends_post_request_when_configured(self):
        """notify() sends a POST request to Telegram when credentials are set."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "bot_token_123"
            settings.telegram_chat_id = "chat_456"
            mock_settings.return_value = settings

            mock_response = MagicMock()
            mock_response.status_code = 200

            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)

            with patch("httpx.AsyncClient", return_value=mock_client):
                await notify("Hello Telegram!")
                mock_client.post.assert_called_once()

    async def test_posts_to_correct_url(self):
        """notify() posts to the Telegram bot API URL with the correct token."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "mytoken"
            settings.telegram_chat_id = "99999"
            mock_settings.return_value = settings

            mock_response = MagicMock()
            mock_response.status_code = 200

            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)

            with patch("httpx.AsyncClient", return_value=mock_client):
                await notify("Alert!")
                call_url = mock_client.post.call_args[0][0]
                assert "mytoken" in call_url
                assert "sendMessage" in call_url

    async def test_includes_message_in_payload(self):
        """notify() includes the message text in the POST payload."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "tok"
            settings.telegram_chat_id = "cid"
            mock_settings.return_value = settings

            mock_response = MagicMock()
            mock_response.status_code = 200

            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)

            with patch("httpx.AsyncClient", return_value=mock_client):
                await notify("Kill switch activated")
                kwargs = mock_client.post.call_args[1]
                assert kwargs["json"]["text"] == "Kill switch activated"

    async def test_logs_warning_on_non_200_response(self, caplog):
        """notify() logs a warning when Telegram returns a non-200 status."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "tok"
            settings.telegram_chat_id = "cid"
            mock_settings.return_value = settings

            mock_response = MagicMock()
            mock_response.status_code = 400
            mock_response.text = "Bad Request"

            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)

            with patch("httpx.AsyncClient", return_value=mock_client):
                with caplog.at_level(logging.WARNING, logger="app.core.notifications"):
                    await notify("test")
                assert "400" in caplog.text

    async def test_does_not_raise_on_network_error(self):
        """notify() swallows exceptions and does not raise to the caller."""
        with patch("app.core.notifications.get_settings") as mock_settings:
            settings = MagicMock()
            settings.telegram_bot_token = "tok"
            settings.telegram_chat_id = "cid"
            mock_settings.return_value = settings

            mock_client = AsyncMock()
            mock_client.post = AsyncMock(side_effect=Exception("Network error"))
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)

            with patch("httpx.AsyncClient", return_value=mock_client):
                # Should not raise
                await notify("test")
