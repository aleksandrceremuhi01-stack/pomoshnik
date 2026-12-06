"""Руки: безопасные действия на компьютере (найти, открыть, прочитать, создать, изменить файл,
открыть сайт, вернуть как было).

Удаления, перемещения, переименования и запуска команд здесь нет и не будет.
Все правила безопасности проверяет программа (bezopasnost.py), а не GigaChat.
"""

import logging
from pathlib import Path

zhurnal = logging.getLogger(__name__)

# Как папки называются для человека
RUSSKIE_NAZVANIYA = {
    "documents": "Документы",
    "desktop": "Рабочий стол",
    "downloads": "Загрузки",
    "pictures": "Изображения",
}


def razreshennye_papki(nastrojki, sistema) -> tuple[dict, Path]:
    """Какие папки можно трогать и куда класть новые документы.

    Если в настройках задана папка для проверки, работаем ТОЛЬКО в ней (внутри Документов):
    так во время разработки помощник не тронет настоящие файлы.
    """
    papki = sistema.papki_polzovatelya()
    if nastrojki.papka_proverki:
        papka = papki["documents"] / nastrojki.papka_proverki
        papka.mkdir(parents=True, exist_ok=True)
        return {nastrojki.papka_proverki: papka}, papka
    korni = {RUSSKIE_NAZVANIYA[k]: papki[k] for k in nastrojki.razreshennye_papki if k in papki}
    return korni, papki["documents"]


def sozdat_ruki(nastrojki, sistema, papka_kopij: Path):
    from pomoshnik.ruki.dejstviya import Ruki
    from pomoshnik.ruki.kopii import Kopii

    korni, papka_dokumentov = razreshennye_papki(nastrojki, sistema)
    zhurnal.info("Руки готовы, разрешённых папок: %s", len(korni))
    return Ruki(korni, papka_dokumentov, Kopii(papka_kopij), sistema)
