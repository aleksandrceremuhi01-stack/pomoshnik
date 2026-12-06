"""Разговор: связывает уши, голос и окно.

Получает события от ушей («услышал имя», «готова фраза», «не расслышал»),
показывает их на экране и отвечает голосом.
Пока помощник говорит, он не слушает: иначе он услышит сам себя.

Если есть «мозг» (GigaChat), фраза уходит ему, а ответ показывается и звучит вслух.
Без мозга (например, в проверках) помощник просто повторяет услышанное.
"""

import logging
import time

from pomoshnik.ruki.bezopasnost import ponyat_otvet

zhurnal = logging.getLogger(__name__)

# Все сообщения для человека — в одном месте, простыми словами
SOOBSHCHENIYA = {
    "skachivayu": "Готовлюсь к первому запуску. Скачиваю модель речи: {}%",
    "net_interneta": "Не получилось скачать модель речи. Проверьте интернет и запустите программу ещё раз.",
    "net_mikrofona": "Не нашёл микрофон. Подключите микрофон и запустите программу ещё раз.",
    "zhdu": "Жду. Позовите меня: «{}»",
    "slushayu": "Слушаю",
    "dumayu": "Думаю",
    "da_ili_net": "Скажите «да» или «нет»",
    "chitayu": "Читаю",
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
                 mozg=None, zhdat_podtverzhdeniya_sek: float = 15.0):
        self.okno = okno
        self.golos = golos
        self.ushi = ushi
        self.mikrofon = mikrofon
        self.imya = imya
        self.poslednij_otvet = ""  # пригодится для кнопки «Повторить» на шаге 4
        # Сколько подождать после своей речи: эхо в комнате доходит до микрофона с опозданием
        self.pauza_posle_rechi = pauza_posle_rechi
        self.mozg = mozg  # отвечает на вопросы (otvetit); None — просто повторять
        self.zhdat_podtverzhdeniya_sek = zhdat_podtverzhdeniya_sek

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
            # Никогда не падает, при беде — спокойная фраза. Для действий мозг может
            # спросить «да/нет» и прочитать документ вслух.
            otvet = self.mozg.otvetit(tekst, podtverdit=self.sprosit_da_net, skazat=self.prochitat_vsluh)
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

    def prochitat_vsluh(self, tekst: str) -> None:
        """Читает вслух длинный текст (например, документ) по просьбе человека."""
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["chitayu"])
        self.skazat(tekst)
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["dumayu"])

    def sprosit_da_net(self, vopros: str) -> bool:
        """Спрашивает разрешение вслух и ждёт ответ без имени. True — только если сказали «да».

        Нет ответа за zhdat_podtverzhdeniya_sek секунд, «нет» или что-то непонятное — False.
        """
        self.okno.pokazat_tekst(vopros)
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["da_ili_net"])
        self.skazat(vopros + " Скажите да или нет.")
        otvet = self.uslyshat_otvet()
        razreshil = ponyat_otvet(otvet) if otvet else False
        zhurnal.info("Подтверждение: %s", "да" if razreshil else "нет")
        self.okno.pokazat_sostoyanie(SOOBSHCHENIYA["dumayu"])
        return razreshil

    def uslyshat_otvet(self) -> str | None:
        """Слушает микрофон, пока человек не ответит или не выйдет время. Текст ответа или None."""
        if self.mikrofon is None:
            return None
        self.ushi.zhdat_otveta(self.zhdat_podtverzhdeniya_sek)
        # Запас по часам на случай, если звук перестал приходить
        konec = time.monotonic() + self.zhdat_podtverzhdeniya_sek + 5
        while time.monotonic() < konec:
            kusok = self.mikrofon.sleduyushchij()
            if kusok is None:
                continue
            for sobytie in self.ushi.prinyat_zvuk(kusok):
                if sobytie.vid == "fraza":
                    self.okno.pokazat_tekst(sobytie.tekst[:1].upper() + sobytie.tekst[1:])
                    return sobytie.tekst
                if sobytie.vid == "ne_rasslyshal":
                    return None
        return None
