"""Копии документов перед изменением и «верни как было».

Перед каждым изменением файла его копия кладётся в папку backups (в папке программы).
Список копий хранится в файле backups/spisok.json. «Верни как было» берёт последнюю копию.
Копии сами не удаляются (удалять программа не умеет вообще).
"""

import json
import logging
import shutil
import time
from pathlib import Path

zhurnal = logging.getLogger(__name__)


class Kopii:
    def __init__(self, papka: Path):
        self.papka = Path(papka)
        self.spisok_fajl = self.papka / "spisok.json"

    def _spisok(self) -> list[dict]:
        try:
            dannye = json.loads(self.spisok_fajl.read_text(encoding="utf-8"))
            return dannye if isinstance(dannye, list) else []
        except (FileNotFoundError, ValueError, OSError):
            return []

    def _zapisat(self, spisok: list[dict]) -> None:
        self.papka.mkdir(parents=True, exist_ok=True)
        self.spisok_fajl.write_text(json.dumps(spisok, ensure_ascii=False, indent=1), encoding="utf-8")

    def _skopirovat(self, put: Path) -> Path:
        papka = self.papka / time.strftime("%Y-%m-%d_%H-%M-%S")
        nomer = 1
        while papka.exists():
            nomer += 1
            papka = self.papka / (time.strftime("%Y-%m-%d_%H-%M-%S") + f"_{nomer}")
        papka.mkdir(parents=True)
        kopiya = papka / put.name
        shutil.copy2(put, kopiya)
        return kopiya

    def sohranit(self, put: Path) -> Path:
        """Делает копию файла перед изменением и запоминает её."""
        kopiya = self._skopirovat(put)
        spisok = self._spisok()
        spisok.append({"fajl": str(put), "kopiya": str(kopiya)})
        self._zapisat(spisok)
        return kopiya

    def poslednyaya(self) -> dict | None:
        """Последняя копия: {"fajl": где документ, "kopiya": где копия} или None."""
        spisok = self._spisok()
        return spisok[-1] if spisok else None

    def vernut(self) -> Path:
        """Возвращает последний изменённый файл как было. Возвращает путь файла.

        Текущую версию тоже сохраняем в копиях (без записи в список) — на всякий случай.
        """
        spisok = self._spisok()
        if not spisok:
            raise FileNotFoundError("копий нет")
        zapis = spisok.pop()
        fajl, kopiya = Path(zapis["fajl"]), Path(zapis["kopiya"])
        # Копия обязана лежать в папке копий (защита от подменённого списка)
        if not kopiya.resolve().is_relative_to(self.papka.resolve()) or not kopiya.is_file():
            raise FileNotFoundError("копия не найдена")
        if fajl.exists():
            self._skopirovat(fajl)
        shutil.copy2(kopiya, fajl)
        self._zapisat(spisok)
        return fajl
