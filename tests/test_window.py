"""Проверка закрытия окна и горячей клавиши F9 без Windows/Qt.

    python tests/test_window.py
"""
import ast
import contextlib
import io
import sys
from pathlib import Path
from types import SimpleNamespace

import _console  # noqa: E402

_console.enable()
ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "window.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
FAILS = []


def check(name, got, want):
    ok = got == want
    tail = "" if ok else f" — ожидалось {want}"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}{tail}")
    if not ok:
        FAILS.append(name)


def method(class_name, name):
    cls = next(node for node in TREE.body
               if isinstance(node, ast.ClassDef) and node.name == class_name)
    return next(node for node in cls.body
                if isinstance(node, ast.FunctionDef) and node.name == name)


keyboard = SimpleNamespace(remove_hotkey=lambda handle: None)
namespace = {"keyboard": keyboard, "sys": sys}
for name in ("unregister_hotkey", "closeEvent"):
    function = method("LiteCap", name)
    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, "app/window.py", "exec"), namespace)


class Event:
    def __init__(self):
        self.accepted = False
        self.ignored = False

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


class Status:
    def __init__(self):
        self.text = ""

    def setText(self, text):
        self.text = text


class Window:
    unregister_hotkey = namespace["unregister_hotkey"]
    closeEvent = namespace["closeEvent"]

    def __init__(self):
        self.hotkey_handle = "f9-handler"
        self.recording = self.saving = self.closing = False
        self.status = Status()
        self.finished = 0
        self.recording_controller = SimpleNamespace(finish=self.finish)

    def finish(self):
        self.finished += 1

    def t(self, key):
        return key


print("-- горячая клавиша при закрытии --")
removed = []
keyboard.remove_hotkey = removed.append
window = Window()
event = Event()
window.closeEvent(event)
check("окно отмечено закрытием", window.closing, True)
check("холостое окно закрывается", event.accepted, True)
check("F9 снят", removed, ["f9-handler"])
check("handle сброшен", window.hotkey_handle, None)
window.closeEvent(Event())
check("повторный closeEvent не снимает F9 снова", removed, ["f9-handler"])

print("-- закрытие во время записи и склейки --")
window = Window()
window.recording = True
event = Event()
window.closeEvent(event)
check("закрытие во время записи отложено", event.ignored, True)
check("запись остановлена", window.finished, 1)
check("F9 остаётся до фактического закрытия", removed, ["f9-handler"])

window = Window()
window.saving = True
event = Event()
window.closeEvent(event)
check("закрытие во время склейки отложено", event.ignored, True)
check("статус ожидания показан", window.status.text, "saving_wait")
check("F9 остаётся при склейке", removed, ["f9-handler"])

print("-- ошибка backend горячих клавиш --")
keyboard.remove_hotkey = lambda handle: (_ for _ in ()).throw(RuntimeError("нет клавиатурного hook"))
window = Window()
with contextlib.redirect_stderr(io.StringIO()) as errors:
    window.closeEvent(Event())
check("ошибка не мешает закрытию", window.closing, True)
check("handle сброшен после ошибки", window.hotkey_handle, None)
check("ошибка записана в stderr", "F9" in errors.getvalue(), True)

print("\n-- регистрация сохраняет handle --")
initializer = method("LiteCap", "__init__")
registrations = [node for node in ast.walk(initializer)
                 if isinstance(node, ast.Assign)
                 and isinstance(node.value, ast.Call)
                 and isinstance(node.value.func, ast.Attribute)
                 and node.value.func.attr == "add_hotkey"]
check("результат add_hotkey сохранён", len(registrations), 1)
if registrations:
    target = registrations[0].targets[0]
    check("handle принадлежит окну",
          isinstance(target, ast.Attribute) and target.attr, "hotkey_handle")
    check("горячая клавиша не изменилась",
          isinstance(registrations[0].value.args[0], ast.Constant)
          and registrations[0].value.args[0].value, "f9")

print()
print("ИТОГ:", "окно и F9 проверены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
