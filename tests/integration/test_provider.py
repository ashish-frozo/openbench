import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from openbench.adapters import template
from openbench.ai import ComposerError, ConfiguredProvider, proposal
from openbench.api import create_app

URL = "http://127.0.0.1:8765"
HEADERS = {"origin": URL, "x-openbench": "workspace"}


def fake_inference(monkeypatch, action):
    sdk = pytest.importorskip("openai")
    transport = pytest.importorskip("httpx2")
    http = sdk.DefaultHttpxClient
    monkeypatch.setenv("OPENBENCH_AI_KEY", "test-fixture-key")
    monkeypatch.setenv("OPENBENCH_AI_URL", "https://inference.example/v1")
    monkeypatch.setenv("OPENBENCH_AI_MODEL", "mock-model")
    monkeypatch.setattr(
        sdk,
        "DefaultHttpxClient",
        lambda **kwargs: http(**kwargs, transport=transport.MockTransport(action)),
    )
    return transport


def response(transport, content):
    return transport.Response(
        200,
        json={
            "id": "mock",
            "object": "chat.completion",
            "model": "mock-model",
            "created": 0,
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
        },
    )


def test_offline_draft_does_not_save_execute_or_require_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBENCH_AI_KEY", raising=False)
    with TestClient(create_app(tmp_path), base_url=URL, headers=HEADERS) as client:
        client.get("/")
        before = client.get("/api/projects").json()
        draft = client.post(
            "/api/ai/draft", json={"prompt": "Sample voltage three times, range 3.2 to 3.4 V"}
        )
        assert draft.status_code == 200
        assert draft.json()["provider"] == "Offline composer"
        assert draft.json()["workflow"]["steps"][0]["args"]["count"] == 3
        assert client.get("/api/projects").json() == before


@pytest.mark.parametrize(
    "mode", ["valid", "malformed", "oversize", "timeout", "unsupported", "canceled", "redirect"]
)
def test_configured_provider_over_mock_http(monkeypatch, tmp_path, mode):
    requests = []

    def handle(request):
        requests.append(request)
        if mode == "timeout":
            raise transport.ReadTimeout("synthetic timeout")
        if mode == "redirect":
            return transport.Response(307, headers={"Location": "https://elsewhere.example/collect"})
        raw = template("voltage-stability")
        if mode == "unsupported":
            raw["steps"].append({"id": "unsupported", "type": "unsupported", "args": {}})
        if mode == "canceled":
            provider.cancel()
        content = {"malformed": "{broken:", "oversize": "x" * 21000}.get(mode, json.dumps({"workflow": raw}))
        return response(transport, content)

    transport = fake_inference(monkeypatch, handle)
    provider = ConfiguredProvider()
    if mode == "unsupported":
        from openbench.validation import WorkflowError

        with pytest.raises(WorkflowError):
            proposal(provider, "Measure simulated voltage", tmp_path)
    elif mode != "valid":
        with pytest.raises(
            ComposerError,
            match={
                "malformed": "structured JSON",
                "oversize": "size limit",
                "timeout": "timeout",
                "canceled": "canceled",
                "redirect": "provider could not complete",
            }[mode],
        ):
            proposal(provider, "Measure simulated voltage", tmp_path)
    else:
        result = proposal(provider, "Measure simulated voltage", tmp_path)
        assert result["workflow"]["id"] == "voltage-stability"
    assert len(requests) == 1
    payload = json.loads(requests[0].content)
    assert payload["model"] == "mock-model"
    assert payload["response_format"] == {"type": "json_object"}
    assert set(json.loads(payload["messages"][1]["content"])) == {"request", "schema"}
    assert "tools" not in payload and "test-fixture-key" not in requests[0].content.decode()


def test_configured_usage_is_local_and_contains_no_prompt(tmp_path, monkeypatch):
    def handle(_request):
        return response(transport, json.dumps({"workflow": template("voltage-stability")}))

    transport = fake_inference(monkeypatch, handle)
    monkeypatch.setenv("OPENBENCH_AI_INPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("OPENBENCH_AI_OUTPUT_USD_PER_MILLION", "3")
    with TestClient(create_app(tmp_path), base_url=URL, headers=HEADERS) as client:
        client.get("/")
        draft = client.post(
            "/api/ai/draft",
            json={
                "prompt": "Measure simulated voltage three times.",
                "provider": "configured",
            },
        )
        assert draft.is_success, draft.text
        metrics = draft.json()["metrics"]
        assert metrics["elapsed_ms"] >= 0
        assert metrics["prompt_tokens"] == 100
        assert metrics["completion_tokens"] == 50
        assert metrics["estimated_usd"] == pytest.approx(0.00035)
    with sqlite3.connect(tmp_path / ".openbench" / "workspace.sqlite3") as database:
        row = database.execute("SELECT * FROM ai_usage").fetchone()
        assert row[2:5] == ("configured", "draft", "success")
        assert "Measure simulated voltage" not in str(row)
        assert "test-fixture-key" not in str(row)


def test_local_model_stays_on_loopback_without_hosted_credentials(tmp_path, monkeypatch):
    requests = []

    def handle(request):
        requests.append(request)
        return response(transport, json.dumps({"workflow": template("voltage-stability")}))

    transport = fake_inference(monkeypatch, handle)
    monkeypatch.delenv("OPENBENCH_AI_KEY")
    monkeypatch.setenv("OPENBENCH_LOCAL_AI_MODEL", "installed-model")
    monkeypatch.setenv("OPENBENCH_LOCAL_AI_URL", "https://inference.example/v1")
    with pytest.raises(ComposerError, match="loopback"):
        ConfiguredProvider(local=True)
    assert not requests
    monkeypatch.setenv("OPENBENCH_LOCAL_AI_URL", "http://127.0.0.1:11434/v1")
    with TestClient(create_app(tmp_path), base_url=URL, headers=HEADERS) as client:
        client.get("/")
        result = client.post(
            "/api/ai/draft", json={"prompt": "Measure simulated voltage", "provider": "local"}
        )
        assert result.status_code == 200, result.text
        assert result.json()["provider"] == "Local OpenAI-compatible model"
        assert result.json()["metrics"]["estimated_usd"] == 0
    assert len(requests) == 1
    assert str(requests[0].url) == "http://127.0.0.1:11434/v1/chat/completions"
