"""Запуск программы: python -m pomoshnik

Пока это только заготовка: загружает настройки, включает журнал и сообщает, что всё готово.
"""

import logging

from pomoshnik import __version__, sistema
from pomoshnik.nastrojki import zagruzit_klyuch_gigachat, zagruzit_nastrojki
from pomoshnik.zhurnal import nastroit_zhurnal


def main() -> None:
    klyuch = zagruzit_klyuch_gigachat()
    fajl_zhurnala = nastroit_zhurnal(sekrety=[klyuch] if klyuch else [])
    n = zagruzit_nastrojki()
    logging.getLogger("pomoshnik").info(
        "Запуск, версия %s, система %s", __version__, sistema.kakaya_sistema()
    )
    print(f"Помощник, версия {__version__}. Заготовка проекта работает.")
    print(f"Система: {sistema.tekushchaya().NAZVANIE}.")
    print(f"Имя помощника: {n.imya}. Модель: {n.model}.")
    print("Ключ GigaChat: " + ("найден." if klyuch else "пока не добавлен (это нормально, добавим на шаге 2)."))
    print(f"Журнал пишется сюда: {fajl_zhurnala}")


if __name__ == "__main__":
    main()
