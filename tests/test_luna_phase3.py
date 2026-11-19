from crescent.config import Profile, Region
from crescent.dict.jisho import lookup as dict_lookup
from crescent.network.server import ApiServer
from crescent.pipeline import CaptureService
from crescent.translate.chain import TranslatorChain
from crescent.tts.speak import available_engines


def test_profile_extra_regions_roundtrip(tmp_path, monkeypatch):
    import crescent.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(cfg_mod, "profiles_dir", lambda: tmp_path / "profiles")
    p = Profile(name="g", region=Region(0, 0, 100, 50))
    p.extra_regions = [{"x": 10, "y": 10, "w": 50, "h": 20}]
    p.game_exe = "/games/foo.exe"
    p.hook_codes = ["H1234"]
    p.save()
    q = Profile.load("g")
    assert q.extra_regions == [{"x": 10, "y": 10, "w": 50, "h": 20}]
    assert q.game_exe == "/games/foo.exe"
    assert q.hook_codes == ["H1234"]
    assert len(q.all_regions()) == 2


def test_capture_grab_all_single(tmp_path, monkeypatch):
    # No backends available in CI -> grab_all returns [] without crashing.
    from crescent.config import Profile as P
    from crescent.config import Region as R
    prof = P(name="x", region=R(0, 0, 20, 20))
    caps = CaptureService(wayland=False).grab_all(prof, None)
    assert isinstance(caps, list)


def test_pipeline_run_all_empty():
    from crescent.config import AppConfig
    from crescent.config import Profile as P
    from crescent.pipeline import TranslationPipeline
    cfg = AppConfig(translators=["google"])
    prof = P(name="d")
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = prof
    pipe.ocr = None
    from crescent.translate.chain import TranslatorChain as TC
    pipe.chain = TC([], use_cache=False)
    pipe._last = None
    r = pipe.run_all([], [])
    assert r.skipped


def test_tts_available_returns_list():
    assert isinstance(available_engines(), list)


def test_api_server_health():
    srv = ApiServer(host="127.0.0.1", port=0,
                    chain_factory=lambda: TranslatorChain.from_names(
                        ["google"], use_cache=False))
    assert srv.start()
    import json
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/health", timeout=5) as r:
        data = json.loads(r.read().decode())
    assert data.get("ok") is True
    srv.stop()
    assert not srv.running


def test_api_server_factory_is_per_instance():
    # Regression: the chain factory used to live on the shared handler
    # *class*, so a second ApiServer clobbered the first one's factory.
    from crescent.translate.base import TranslateResult, Translator

    class Marker(Translator):
        def __init__(self, name):
            self.name = name

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult(text, self.name)

    def factory_for(name):
        return lambda: TranslatorChain([Marker(name)], use_cache=False)

    import json
    import urllib.request

    a = ApiServer(host="127.0.0.1", port=0, chain_factory=factory_for("alpha"))
    b = ApiServer(host="127.0.0.1", port=0, chain_factory=factory_for("beta"))
    assert a.start() and b.start()
    try:
        names = []
        for srv in (a, b):
            url = f"http://127.0.0.1:{srv.port}/api/list/translator"
            with urllib.request.urlopen(url, timeout=5) as r:
                data = json.loads(r.read().decode())
            names.append(data["translators"])
        assert names == [["alpha"], ["beta"]]

        # The binding half of the regression: /api/translate must run the
        # per-instance factory (pre-fix it raised TypeError -> HTTP 500).
        url = (f"http://127.0.0.1:{a.port}/api/translate"
               "?text=hi&src=English&dst=Japanese")
        with urllib.request.urlopen(url, timeout=5) as r:
            data = json.loads(r.read().decode())
        assert data["provider"] == "alpha" and data["dst"] == "hi"
    finally:
        a.stop()
        b.stop()


def test_dict_lookup_empty():
    assert dict_lookup("") == []
