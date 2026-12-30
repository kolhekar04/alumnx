from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from google.genai import errors

import gemini_client
import smoke_test_gemini


@pytest.mark.parametrize("key", [None, "", gemini_client.KEY_PLACEHOLDER])
def test_gemini_client_skips_missing_or_placeholder_key(monkeypatch, key):
    if key is None:
        monkeypatch.delenv(gemini_client.KEY_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(gemini_client.KEY_ENV_VAR, key)
    with patch("gemini_client.load_dotenv"), patch("gemini_client.genai.Client") as sdk:
        assert gemini_client.create_gemini_client() is None
        sdk.assert_not_called()


def test_gemini_client_uses_organizer_proxy(monkeypatch):
    monkeypatch.setenv(gemini_client.KEY_ENV_VAR, "fictional-test-key")
    with patch("gemini_client.load_dotenv"), patch("gemini_client.genai.Client") as sdk:
        assert gemini_client.create_gemini_client() is sdk.return_value
        assert sdk.call_args.kwargs["api_key"] == "fictional-test-key"
        assert sdk.call_args.kwargs["http_options"]["base_url"] == gemini_client.PROXY_BASE_URL
        assert sdk.call_args.kwargs["http_options"]["retry_options"]["attempts"] == 1


def test_embedding_uses_one_text_and_shared_dimension():
    client = Mock()
    values = [0.25] * gemini_client.EMBEDDING_DIMENSION
    client.models.embed_content.return_value = SimpleNamespace(
        embeddings=[SimpleNamespace(values=values)]
    )

    assert gemini_client.embed_text(client, "Fictional passage") == values

    client.models.embed_content.assert_called_once()
    args = client.models.embed_content.call_args.kwargs
    assert args["model"] == gemini_client.EMBEDDING_MODEL
    assert args["contents"] == "Fictional passage"
    assert args["config"].output_dimensionality == gemini_client.EMBEDDING_DIMENSION


def test_smoke_check_reports_safe_categories_and_attempts_both_models(capsys):
    client = Mock()
    client.models.generate_content.side_effect = [
        errors.ClientError(429, {"message": "Rate limit per minute: fictional-test-key"}),
        errors.ClientError(429, {"message": "Monthly budget exhausted: fictional-test-key"}),
    ]
    with patch("smoke_test_gemini.create_gemini_client", return_value=client), patch(
        "smoke_test_gemini.logging.disable"
    ):
        assert smoke_test_gemini.main() == 1

    assert capsys.readouterr().out.splitlines() == [
        "gemini-3.5-flash-lite: failed (rate limited)",
        "gemini-3.1-flash-lite: failed (budget or credits exhausted)",
    ]
    assert [call.kwargs["model"] for call in client.models.generate_content.call_args_list] == [
        smoke_test_gemini.ORGANIZER_SMOKE_MODEL,
        gemini_client.DEFAULT_GENERATION_MODEL,
    ]
    client.close.assert_called_once()
