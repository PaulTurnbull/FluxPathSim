"""A permissive stand-in for PySide6 and Matplotlib's Qt backend, for smoke-testing the window code where PySide6
is not installed (Claude's workspace). Every attribute exists, every call succeeds, signals never fire; the tests
call the window's slots directly. Real-Qt behaviour is checked by the same tests on a machine with PySide6."""

import types


class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Dummy()


class _Dummy(metaclass=_Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Dummy()

    def __call__(self, *a, **k):
        return _Dummy()

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __index__(self):
        return 0

    __int__ = __index__

    def __or__(self, other):
        return self

    __ror__ = __and__ = __or__

    def __lt__(self, other):
        return False

    __le__ = __gt__ = __ge__ = __lt__


class _Module(types.ModuleType):
    def __init__(self, name):
        super().__init__(name)
        self._classes = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name not in self._classes:
            self._classes[name] = type(name, (_Dummy,), {})
        return self._classes[name]


def install(monkeypatch) -> None:
    pyside = _Module("PySide6")
    for sub in ("QtCore", "QtGui", "QtWidgets"):
        m = _Module(f"PySide6.{sub}")
        if sub == "QtCore":
            m._classes["Slot"] = lambda *a, **k: (lambda f: f)      # decorator: keeps the method, as in PySide6
        setattr(pyside, sub, m)
        monkeypatch.setitem(__import__("sys").modules, f"PySide6.{sub}", m)
    pyside.__path__ = []
    monkeypatch.setitem(__import__("sys").modules, "PySide6", pyside)
    monkeypatch.setitem(__import__("sys").modules, "matplotlib.backends.backend_qtagg",
                        _Module("matplotlib.backends.backend_qtagg"))
