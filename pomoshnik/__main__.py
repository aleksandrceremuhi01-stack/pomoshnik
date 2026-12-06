"""Запуск программы.

    python -m pomoshnik                  — открыть окно, слушать микрофон и отвечать
    python -m pomoshnik --info           — только показать сведения о программе (для проверки)
    python -m pomoshnik --skazhi "текст" — произнести текст голосом и выйти (проверка голоса)
"""

import logging
import sys
import threading

from pomoshnik import __version__, sistema
from pomoshnik.nastrojki import Nastrojki, zagruzit_klyuch_gigachat, zagruzit_nastrojki
from pomoshnik.razgovor import SOOBSHCHENIYA, Razgovor
from pomoshnik.zhurnal import nastroit_zhurnal

zhurnal = logging.getLogger("pomoshnik")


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


def proverit_golos(n: Nastrojki, tekst: str) -> None:
    """Произносит текст и сообщает, каким голосом. Для проверки голоса без микрофона."""
    from pomoshnik.golos import Golos

    golos = Golos(n.skorost_rechi, n.golos)
    if not golos.est_golos:
        print(golos.problema)
        return
    print(f"Говорю голосом: {golos.dvizhok.imya}")
    golos.skazat(tekst)


def rabota_ushej(n: Nastrojki, okno) -> None:
    """Работает в отдельном потоке: готовит модель, голос и микрофон, потом слушает и отвечает."""
    from pomoshnik.golos import Golos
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

        # Голос создаём в этом же потоке: на Windows он должен говорить там, где создан
        golos = Golos(n.skorost_rechi, n.golos)
        if not golos.est_golos:
            # Без голоса работаем дальше, но честно пишем на экране, что не так
            okno.pokazat_tekst(golos.problema)

        raspoznavatel = sozdat_raspoznavatel(
            PAPKA_MODELEJ, n.imya, n.pauza_konca_frazy_sek, PAPKA_MODELEJ / "vremennoe"
        )
        ushi = Ushi(raspoznavatel, n.imya)
        zhurnal.info("Уши и голос готовы, жду имя")

        with Mikrofon(CHASTOTA) as mikrofon:
            razgovor = Razgovor(okno, golos, ushi, mikrofon, n.imya)
            razgovor.zhdu()
            while True:
                kusok = mikrofon.sleduyushchij()
                if kusok is None:
                    continue
                for sobytie in ushi.prinyat_zvuk(kusok):
                    razgovor.obrabotat(sobytie)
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
    if "--skazhi" in sys.argv:
        nomer = sys.argv.index("--skazhi")
        tekst = " ".join(sys.argv[nomer + 1:]) or f"Здравствуйте! Я {n.imya}, ваш помощник."
        proverit_golos(n, tekst)
        return

    from pomoshnik.okno.prostoe import ProstoeOkno

    okno = ProstoeOkno(n.razmer_shrifta, f"Помощник {n.imya}")
    threading.Thread(target=rabota_ushej, args=(n, okno), daemon=True).start()
    okno.zapustit()
    zhurnal.info("Окно закрыто, выход")


if __name__ == "__main__":
    main()
