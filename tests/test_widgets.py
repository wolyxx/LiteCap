"""Проверка типов виджетов и helpers в `settings.py`.

Без Qt структура проверяется через AST; сигналы и создание виджетов требуют Windows/Qt.

    python tests/test_widgets.py
"""
import ast
import sys
from pathlib import Path

import _console  # noqa: E402

_console.enable()
ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "settings.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
FAILS = []

WIDGETS = ("QSpinBox", "QComboBox", "QLabel", "QCheckBox", "QPushButton")
# методы, которые есть только у одного из двух классов
SPIN_ONLY = {"setButtonSymbols", "stepUp", "stepDown", "setSuffix", "setPrefix",
             "setSingleStep", "setMinimum", "setMaximum", "setRange", "setValue", "value"}
COMBO_ONLY = {"currentText", "currentData", "setCurrentText", "setCurrentIndex", "currentIndex",
              "findData", "findText", "addItem", "addItems", "insertItem", "itemText",
              "itemData", "setItemData", "model", "setModel"}


def check(name, got, want):
    ok = got == want
    tail = "" if ok else f" — ожидалось {want}"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}{tail}")
    if not ok:
        FAILS.append(name)


def self_attr(node):
    """Имя из `self.Имя`, иначе None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
       and node.value.id == "self":
        return node.attr
    return None


KIND, CALLS = {}, {}
for node in ast.walk(TREE):
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        cls = node.value.func.id if isinstance(node.value.func, ast.Name) else None
        name = self_attr(node.targets[0])
        if name and cls in WIDGETS:
            KIND[name] = cls
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        name = self_attr(node.func.value)
        if name in KIND:
            CALLS.setdefault(name, set()).add(node.func.attr)

print("-- поля-счётчики и поля-списки --")
for name in sorted(KIND):
    if KIND[name] in ("QSpinBox", "QComboBox"):
        print(f"    {name} — {KIND[name]}")
check("частота — счётчик, разрешение — список",
      [KIND.get("preview_fps_box"), KIND.get("preview_size_box")], ["QSpinBox", "QComboBox"])

print("\n-- методы не своего класса --")
mixed = []
for name, methods in sorted(CALLS.items()):
    for method in sorted(methods):
        if method in SPIN_ONLY and KIND[name] != "QSpinBox":
            mixed.append(f"{name}.{method}() — {KIND[name]} не счётчик")
        if method in COMBO_ONLY and KIND[name] != "QComboBox":
            mixed.append(f"{name}.{method}() — {KIND[name]} не список")
check("смешивания нет", mixed, [])

print("\n-- помощники --")


def helper_methods(function):
    """Методы, которые помощник вызывает на своём аргументе."""
    param = function.args.args[1].arg if len(function.args.args) > 1 else None
    if param is None:
        return set()
    return {node.attr for node in ast.walk(function)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == param}


for function in (n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)):
    used = helper_methods(function) & (SPIN_ONLY | COMBO_ONLY)
    if not used:
        continue
    print(f"    {function.name}() требует {sorted(used)}")
    want = "QSpinBox" if used & SPIN_ONLY else "QComboBox"
    for node in ast.walk(TREE):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == function.name:
            for arg in node.args:
                name = self_attr(arg) or getattr(arg, "attr", None)
                if name in KIND and KIND[name] != want:
                    mixed.append(f"{function.name}(self.{name}) — {KIND[name]}, а надо {want}")

check("все помощники получили свой виджет", mixed, [])
check("spin_row вызывается дважды", SOURCE.count("self.spin_row("), 2)
check("счётчиков в окне ровно два", sum(1 for kind in KIND.values() if kind == "QSpinBox"), 2)

print()
print("ИТОГ:", "виджеты на месте" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
