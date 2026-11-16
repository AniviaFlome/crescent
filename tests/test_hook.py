from crescent.hook.base import HookEvent, HookStatus
from crescent.hook.frida_backend import FridaBackend, _looks_like_game_text
from crescent.hook.manager import HookManager
from crescent.hook.unity import build_agent


class FakeScript:
    def __init__(self):
        self.handler = None
        self.loaded = False

    def on(self, kind, fn):
        self.handler = fn

    def load(self):
        self.loaded = True

    def unload(self):
        self.loaded = False

    def emit(self, text):
        self.handler({"type": "send", "payload": {"text": text, "from": "test"}}, None)


class FakeSession:
    def __init__(self, script):
        self._script = script
        self.detached = False

    def create_script(self, src):
        assert "il2cpp_string_new" in src or "mono_string_new" in src or "rpc.exports" in src
        return self._script

    def detach(self):
        self.detached = True


class FakeFrida:
    def __init__(self):
        self.script = FakeScript()
        self.attached = None

    def attach(self, target):
        self.attached = target
        return FakeSession(self.script)

    def get_local_device(self):
        class P:
            pid = 1234
            name = "TestGame"
        class D:
            def enumerate_processes(self):
                return [P()]
        return D()


def test_filter():
    assert _looks_like_game_text("異議あり!")
    assert _looks_like_game_text("Objection sustained here")
    assert not _looks_like_game_text("x")
    assert not _looks_like_game_text("a" * 600)


def test_agent_kinds():
    for kind in ("il2cpp", "mono", "scanner"):
        src = build_agent(kind)
        assert len(src) > 200
        assert "MAX" in src or "max" in src.lower() or "rpc" in src


def test_attach_flow_and_dedupe():
    got: list = []
    be = FridaBackend(kind="il2cpp", frida_mod=FakeFrida())
    assert be.available()
    assert be.list_processes() == [{"pid": 1234, "name": "TestGame"}]
    st = be.attach("TestGame", got.append)
    assert isinstance(st, HookStatus) and st.attached
    be._script.emit("異議あり!")
    be._script.emit("異議あり!")  # dupe within 1s ignored
    assert len(got) == 1 and isinstance(got[0], HookEvent)
    be._script.emit("noise")
    assert len(got) == 1
    be.detach()
    assert not be.status.attached


def test_manager_collects():
    mgr = HookManager(backend=FridaBackend(frida_mod=FakeFrida()))
    mgr.start("TestGame")
    mgr.backend._script.emit("逆転裁判!")
    mgr.backend._script.emit("逆転裁判!")
    assert mgr.last_text == "逆転裁判!"
    assert len(mgr.events) == 1
    mgr.stop()
