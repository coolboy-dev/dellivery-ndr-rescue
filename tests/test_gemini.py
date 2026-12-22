from unittest.mock import Mock

import httpx
import pytest

from rescue.model import GEMINI_URL, Hint, suggest
from tools import gemini_smoke


def test_gemini_request_and_filtered_input(monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini")
    hint = Hint(language="ta", topic="slot", offset=1, slot="morning", tone="direct")
    result = Mock()
    result.json.return_value = {"choices": [{"message": {"content": hint.model_dump_json()}}]}
    post = Mock(return_value=result)
    monkeypatch.setattr("rescue.model.httpx.post", post)
    assert suggest("Mira Flat 3 9000000000 நாளை காலை") == hint
    assert post.call_args.args == (GEMINI_URL,)
    args = post.call_args.kwargs
    assert args["headers"]["Authorization"] == "Bearer synthetic-gemini"
    assert args["json"]["model"] == "gemini-3.1-flash-lite"
    assert args["json"]["messages"][-1]["content"] == "நாளை காலை"
    assert args["json"]["response_format"]["type"] == "json_schema"
    assert "synthetic-gemini" not in str(args["json"]) + caplog.text


@pytest.mark.parametrize("failure", ["timeout", "quota", "malformed"])
def test_gemini_failure_stays_local(client, service, monkeypatch, failure):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-other")
    monkeypatch.setenv("NDR_MODEL", "other")
    result = httpx.Response(429 if failure == "quota" else 200, json={"choices": []},
                            request=httpx.Request("POST", GEMINI_URL))
    post = Mock(return_value=result, side_effect=httpx.ReadTimeout("timeout") if failure == "timeout" else None)
    monkeypatch.setattr("rescue.model.httpx.post", post)
    root = "/api/eval/conversations"
    start = client.post(root, json={"awb": "LOCAL-001", "tms_api_key": "local-alpha"})
    url = f"{root}/{start.json()['conversation_id']}/messages"
    assert "2026-12-22" in client.post(url, json={"text": "tomorrow evening"}).text
    assert not service.tms.actions
    assert "booked" in client.post(url, json={"text": "yes"}).text
    post.assert_called_once()
    assert post.call_args.args == (GEMINI_URL,)


def test_smoke_fails_on_missing_hint(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini")
    monkeypatch.setattr(gemini_smoke, "suggest", lambda _: None)
    with pytest.raises(SystemExit, match="no valid Gemini hint"):
        gemini_smoke.main()
