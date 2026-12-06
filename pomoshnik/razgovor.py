"""Разговор: связывает уши, голос и окно.

Получает события от ушей («услышал имя», «готова фраза», «не расслышал»),
показывает их на экране и отвечает голосом.
Пока помощник говорит, он не слушает: иначе он услышит сам себя.

Если есть «мозг» (GigaChat), фраза уходит ему, а ответ показывается и звучит вслух.
Без мозга (например, в проверках) помощник просто повторяет услышанное.
"""

import logging
import time

zhurnal = logging.getLogger(__name__)

# Все сообщения для человека — в одном месте, простыми словами
SOOBSHCHENIYA = {
    "skachivayu": "Готовлюсь к первому запуску. Скачиваю модель речи: {}%",
    "net_interneta": "Не получилось скачать модель речи. Проверьте интернет и запустите программу ещё раз.",
    "net_mikrofona": "Не нашёл микрофон. Подключите микрофон и запустите программу ещё раз.",
    "zhdu": "Жду. Позовите меня: «{}»",
    "slushayu": "Слушаю",
    "dumayu": "Думаю",
    "otvechayu": "Отвечаю",
    "ne_rasslyshal": "Не расслышал. Скажите ещё раз, пожалуйста.",
    "oshibka": "Что-то пошло не так. Закройте программу и запустите её ещё раз.",
}


class Razgovor:
    """Обрабатывает события ушей: показывает на экране и говорит вслух.

    okno — окно (pokazat_sostoyanie, pokazat_tekst)
    golos — голос (skazat)
    ushi — уши (sbrosit: забыть всё, что было услышано)
    mikrofon — микрофон (ochistit: выбросить накопившийся звук) или None
    """

    def __init__(self, okno, golos, ushi, mikrofon, imya: str, pauza_posle_rechi: float = 0.4,
                 mozg=None):
        self.okno = okno
        self.golos = golos
        self.ushi = ushi
        self.mikrofon = mikrofon
        self.imya = imya
        self.poslednij_otvet = ""  # пригодится для кнопки «Повторить» на шаге 4
        # Сколько подождать после своей речи: эхо в комнате доходит до микрофона с опозданием
        self.pauza_posle_rechi = pauza_posle_rechi
        self.mozg = mozg  # отвечает на вопросы (otvetit); None — просто повторять

    def zhdu(self) -> None:
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["zhdu"].format(self.imya))

    def obrabotat(self, sobytie) -> None:
        # В журнал пишем только вид события, без текста: там могут быть личные данные
        zhurnal.info("Событие: %s", sobytie.vid)
        if sobytie.vid == "imya":
            self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["slushayu"])
        elif sobytie.vid == "fraza":
            tekst = sobytie.tekst[:1].upper() + sobytie.tekst[1:]
            self.okno.pokazat_tekst(tekst)
            if self.mozg is None:
                self.otvetit(f"Вы сказали: {sobytie.tekst}")
                return
            self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["dumayu"])
            otvet = self.mozg.otvetit(tekst)  # никогда не падает, при беде — спокойная фраза
            self.okno.pokazat_tekst(otvet)
            self.otvetit(otvet)
        elif sobytie.vid == "ne_rasslyshal":
            self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["ne_rasslyshal"])
            self.skazat(SOOBSHCHENIYA["ne_rasslyshal"])
            self.zhdu()

    def otvetit(self, otvet: str) -> None:
        """Говорит ответ вслух и снова ждёт имя."""
        self.poslednij_otvet = otvet
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["otvechayu"])
        self.skazat(otvet)
        self.zhdu()

    def skazat(self, tekst: str) -> None:
        """Говорит и потом забывает всё, что микрофон услышал за это время (свой же голос)."""
        self.golos.skazat(tekst)
        time.sleep(self.pauza_posle_rechi)
        if self.mikrofon is not None:
            self.mikrofon.ochistit()
        self.ushi.sbrosit()
