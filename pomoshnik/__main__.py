"""Запуск программы.

    python -m pomoshnik          — открыть окно, слушать микрофон и ждать имя помощника
    python -m pomoshnik --info   — только показать сведения о программе (для проверки)
"""

import logging
import sys
import threading

from pomoshnik import __version__, sistema
from pomoshnik.nastrojki import PAPKA_PROEKTA, Nastrojki, zagruzit_klyuch_gigachat, zagruzit_nastrojki
from pomoshnik.zhurnal import nastroit_zhurnal

zhurnal = logging.getLogger("pomoshnik")

# Все сообщения для человека — в одном месте, простыми словами
SOOBSHCHENIYA = {
    "skachivayu": "Готовлюсь к первому запуску. Скачиваю модель речи: {}%",
    "net_interneta": "Не получилось скачать модель речи. Проверьте интернет и запустите программу ещё раз.",
    "net_mikrofona": "Не нашёл микрофон. Подключите микрофон и запустите программу ещё раз.",
    "zhdu": "Жду. Позовите меня: «{}»",
    "slushayu": "Слушаю",
    "ne_rasslyshal": "Не расслышал. Скажите ещё раз, пожалуйста.",
    "oshibka": "Что-то пошло не так. Закройте программу и запустите её ещё раз.",
}


def pokazat_info(n: Nastrojki, fajl_zhurnala) -> None:
    """Печатает сведения о программе. Ничего не слушает и не скачивает."""
    from pomoshnik.ushi.model import est_li_model

    klyuch = zagruzit_klyuch_gigachat()
    print(f"Помощник, версия {__version__}. Заготовка проекта работает.")
    print(f"Система: {sistema.tekushchaya().NAZVANIE}.")
    print(f"Имя помощника: {n.imya}. Модель: {n.model}.")
    print("Модель речи: " + ("скачана." if est_li_model() else "ещё не скачана (скачается при первом запуске)."))
    print("Ключ GigaChat: " + ("найден." if klyuch else "пока не добавлен (это нормально, добавим на шаге 2)."))
    print(f"Журнал пишется сюда: {fajl_zhurnala}")


def rabota_ushej(n: Nastrojki, okno) -> None:
    """Работает в отдельном потоке: готовит модель, открывает микрофон и слушает."""
    from pomoshnik.ushi.mikrofon import Mikrofon, NetMikrofona, est_li_mikrofon
    from pomoshnik.ushi.model import PAPKA_MODELEJ, est_li_model, skachat_model
    from pomoshnik.ushi.raspoznavanie import CHASTOTA, Ushi, sozdat_raspoznavatel

    try:
        if not est_li_model():
            okno.pokazat_sostoyanie(SOOBSHCHENIYA["skachivayu"].format(0))
            try:
                skachat_model(progress=lambda p: okno.pokazat_sostoyanie(SOOBSHCHENIYA["skachivayu"].format(p)))
            except Exception as oshibka:
                zhurnal.error("Модель не скачалась: %s", type(oshibka).__name__)
                okno.pokazat_sostoyanie(SOOBSHCHENIYA["net_interneta"])
                return

        if not est_li_mikrofon():
            okno.pokazat_sostoyanie(SOOBSHCHENIYA["net_mikrofona"])
            return

        raspoznavatel = sozdat_raspoznavatel(
            PAPKA_MODELEJ, n.imya, n.pauza_konca_frazy_sek, PAPKA_MODELEJ / "vremennoe"
        )
        ushi = Ushi(raspoznavatel, n.imya)
        okno.pokazat_sostoyanie(SOOBSHCHENIYA["zhdu"].format(n.imya))
        zhurnal.info("Уши готовы, жду имя")

        with Mikrofon(CHASTOTA) as mikrofon:
            while True:
                kusok = mikrofon.sleduyushchij()
                if kusok is None:
                    continue
                for s in ushi.prinyat_zvuk(kusok):
                    # В журнал пишем только сам факт события, без текста: там могут быть личные данные
                    zhurnal.info("Событие: %s", s.vid)
                    if s.vid == "imya":
                        okno.pokazat_sostoyanie(SOOBSHCHENIYA["slushayu"])
                    elif s.vid == "fraza":
                        okno.pokazat_tekst(s.tekst[:1].upper() + s.tekst[1:])
                        okno.pokazat_sostoyanie(SOOBSHCHENIYA["zhdu"].format(n.imya))
                    elif s.vid == "ne_rasslyshal":
                        okno.pokazat_sostoyanie(SOOBSHCHENIYA["ne_rasslyshal"])
    except NetMikrofona:
        okno.pokazat_sostoyanie(SOOBSHCHENIYA["net_mikrofona"])
    except Exception:
        # Никаких технических ошибок на экране: подробности только в журнале
        zhurnal.exception("Ошибка в работе ушей")
        okno.pokazat_sostoyanie(SOOBSHCHENIYA["oshibka"])


def main() -> None:
    klyuch = zagruzit_klyuch_gigachat()
    fajl_zhurnala = nastroit_zhurnal(sekrety=[klyuch] if klyuch else [])
    n = zagruzit_nastrojki()
    zhurnal.info("Запуск, версия %s, система %s", __version__, sistema.kakaya_sistema())

    if "--info" in sys.argv:
        pokazat_info(n, fajl_zhurnala)
        return

    from pomoshnik.okno.prostoe import ProstoeOkno

    okno = ProstoeOkno(n.razmer_shrifta, f"Помощник {n.imya}")
    threading.Thread(target=rabota_ushej, args=(n, okno), daemon=True).start()
    okno.zapustit()
    zhurnal.info("Окно закрыто, выход")


if __name__ == "__main__":
    main()
