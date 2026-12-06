"""Всё, что зависит от операционной системы.

Для каждой системы свой файл:
- windows.py — Windows 10 и новее (основная система);
- macos.py   — Mac (macOS);
- drugaya.py — любая другая система (нужна только для автоматических проверок в облаке).

Остальная программа не знает, на какой системе работает: она вызывает
sistema.tekushchaya() и получает нужный файл. Чтобы добавить новую систему,
достаточно добавить ещё один файл здесь.
"""

import sys
from types import ModuleType


def kakaya_sistema() -> str:
    """Возвращает короткое название системы: "windows", "macos" или "drugaya"."""
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "drugaya"


def tekushchaya() -> ModuleType:
    """Возвращает файл с функциями для той системы, на которой сейчас работает программа."""
    imya = kakaya_sistema()
    if imya == "windows":
        from pomoshnik.sistema import windows as modul
    elif imya == "macos":
        from pomoshnik.sistema import macos as modul
    else:
        from pomoshnik.sistema import drugaya as modul
    return modul
