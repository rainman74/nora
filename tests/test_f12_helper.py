import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

killed = []

class Proc:
    def __init__(self, exe):
        self._exe = exe

    def exe(self):
        return self._exe

    def kill(self):
        killed.append(self._exe)


class Conn:
    def __init__(self, pid):
        self.status = "LISTEN"
        self.lport = 8790
        self.pid = pid


def run(exe):
    killed.clear()
    exes = {1: exe}
    fake = types.SimpleNamespace(
        CONN_LISTEN="LISTEN",
        NoSuchProcess=Exception,
        AccessDenied=Exception,
        net_connections=lambda kind: [Conn(1)],
        Process=lambda pid: Proc(exes[pid]),
    )
    old = sys.modules.get("psutil")
    sys.modules["psutil"] = fake
    try:
        return app._stop_nora_listener(8790), list(killed)
    finally:
        if old is None:
            del sys.modules["psutil"]
        else:
            sys.modules["psutil"] = old


own_venv = str(ROOT / "venv" / "Scripts" / "pythonw.exe")
ok, names = run(own_venv)
assert ok is True and names == [own_venv], (ok, names)
own_python = str(next((ROOT / "python").glob("*/pythonw.exe")))
ok, names = run(own_python)
assert ok is True and names, (ok, names)
foreign = str(ROOT.parent / "nora-foreign-test" / "pythonw.exe")
ok, names = run(foreign)
assert ok is False and not names, (ok, names)
print("F12 app helper path guard passed: own venv/python killed, foreign executable ignored")
