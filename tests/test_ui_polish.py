import pytest

from crescent.config import AppConfig
from crescent.translate.base import TranslateError
from crescent.translate.openai_compat import OpenAICompatTranslator


def test_openai_compat_has_no_default_model():
    cfg = AppConfig()
    assert cfg.openai_model == ""
    tr = OpenAICompatTranslator(api_key="k", endpoint="https://example.com/v1")
    assert tr.model == ""
    with pytest.raises(TranslateError, match="model is not set"):
        tr.translate("こんにちは", "Japanese", "English")


def test_provider_test_feedback_and_clean_capabilities(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    ctrl.providerCheckRequested.disconnect()
    try:
        # Provider not in chain still gets checking state and result + toast
        ctrl.testProvider("openai-compat")
        assert ctrl.providerTestResults["openai-compat"]["status"] == "checking"

        ctrl._on_provider_status("openai-compat", False, "Model not set")
        assert ctrl.providerTestResults["openai-compat"] == {
            "status": "down",
            "detail": "Model not set",
        }
        assert any("Model not set" in t for t in toasts)

        ctrl._on_provider_status("google", True, "OK · こんにちは")
        assert ctrl.providerTestResults["google"]["status"] == "ok"
        assert any("Google: OK · こんにちは" in t for t in toasts)

        # Capabilities must not contain pip install instructions
        for cap in ctrl.capabilities:
            assert "pip install" not in cap.get("detail", "").lower()
            assert "pip install" not in cap.get("hint", "").lower()
    finally:
        ctrl.shutdown()
