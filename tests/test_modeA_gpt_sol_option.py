"""GPT-6.2 Sol is an option of Mode A; the default stays Claude Sonnet 4.6."""
from pathlib import Path

import pytest

import dlc.llm.client as lc
from dlc.l3 import debugger

SOL = "gpt-6.2-sol"


def test_modeA_default_is_unchanged(monkeypatch):
    monkeypatch.delenv("DLC_L3_DEBUG_MODEL", raising=False)
    monkeypatch.setattr(lc, "_load_config", lambda: {})
    assert debugger._debug_model() == "claude-sonnet-4-6"


def test_the_modeA_menu_offers_gpt_62_sol_and_modeB_does_not():
    html = (Path(lc.__file__).parent.parent / "web" / "static"
            / "index.html").read_text(encoding="utf-8")
    a = html[html.index('id="l3-a-model"'):html.index('id="l3-b-model"')]
    b = html[html.index('id="l3-b-model"'):]
    assert f'<option value="{SOL}">' in a
    assert '<option value="" selected>model: Sonnet 4.6 (default)' in a
    assert SOL not in b[:b.index("</select>")]
    assert lc.MODEL_CATALOG[SOL]["provider"] == "openai"


def test_gpt_62_sol_is_called_as_it_was_measured(monkeypatch):
    seen = {}

    class _Msg:
        content = "{}"

    class _Choice:
        message = _Msg()
        finish_reason = "stop"

    class _Usage:
        prompt_tokens = 10
        completion_tokens = 20

    class _Resp:
        choices = [_Choice()]
        usage = _Usage()

    class _SDK:
        def __init__(self, *a, **kw):
            self.chat = self
            self.completions = self

        def create(self, **kw):
            seen.update(kw)
            return _Resp()

    monkeypatch.setattr(lc, "OpenAI", _SDK, raising=False)
    monkeypatch.setattr(lc, "_OPENAI_AVAILABLE", True)
    monkeypatch.setattr(lc, "_proxy_config", lambda: (None, None))
    monkeypatch.setattr(lc, "get_api_key", lambda p=None: "sk-test")
    out = lc.call_llm("hi", model=SOL,
                      max_tokens=debugger._max_tokens_for(SOL),
                      effort=debugger._effort_for(SOL))
    assert out["ok"] is True
    assert seen["model"] == SOL
    assert seen["reasoning_effort"] == "low"
    assert seen["max_completion_tokens"] == 8000


@pytest.fixture()
def proxy_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DLC_PROXY_DB", str(tmp_path / "proxy.db"))
    monkeypatch.setenv("DLC_COURSE_TOKEN", "tok")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(lc, "_load_config", lambda: {})
    from fastapi.testclient import TestClient
    from proxy import dlc_proxy

    def upstream(prompt, **kw):
        return {"ok": True, "text": "{}", "error": None,
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "model": kw.get("model")}
    monkeypatch.setattr(lc, "call_llm", upstream)
    return TestClient(dlc_proxy.app, headers={"X-DLC-Token": "tok"})


def _ask(model):
    return {"install_id": "m" * 32, "feature": "modeA", "model": model,
            "prompt": "hi"}


def test_server_without_openai_key_names_it_and_spends_nothing(proxy_env):
    out = proxy_env.post("/v1/llm", json=_ask(SOL)).json()
    assert out["ok"] is False and out["server_misconfigured"] is True
    assert SOL in out["error"] and "instructor" in out["error"]
    health = proxy_env.get("/v1/health").json()
    assert health["openai_key_configured"] is False
    assert health["today_calls"] == 0
    # Claude models are not affected
    assert proxy_env.post("/v1/llm", json=_ask("claude-sonnet-4-6")).json()["ok"]


def test_server_with_openai_key_relays_gpt_62_sol(proxy_env, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    out = proxy_env.post("/v1/llm", json=_ask(SOL)).json()
    assert out["ok"] is True and out["model"] == SOL
    assert proxy_env.get("/v1/health").json()["openai_key_configured"] is True
