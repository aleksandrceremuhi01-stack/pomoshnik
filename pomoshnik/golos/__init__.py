"""Голос: озвучка ответов по-русски, без интернета.

Выбрано пользователем: голос системы (он уже есть в Windows и Mac, бесплатный и разрешён).
Как именно говорить, знает файл системы (sistema/windows.py или sistema/macos.py),
а здесь — общая обёртка: она никогда не роняет программу.
"""

import logging
import os

from pomoshnik import sistema

zhurnal = logging.getLogger(__name__)


class Golos:
    """Говорит текст вслух. Если голоса нет или он сломался, просто молчит и пишет в журнал."""

    def __init__(self, skorost: float, nazvanie: str = ""):
        self.est_golos = False
        self.problema = ""  # что показать человеку, если голоса нет
        self.dvizhok = None
        modul = sistema.tekushchaya()
        if os.environ.get("POMOSHNIK_BEZ_ZVUKA") == "1":
            # Для автоматических проверок: «тихий» голос, который ничего не произносит
            from pomoshnik.sistema import drugaya as modul
        try:
            self.dvizhok = modul.sozdat_golos(skorost, nazvanie)
            self.est_golos = True
        except Exception as oshibka:
            zhurnal.error("Голос не создан: %s", type(oshibka).__name__)
            self.problema = modul.KAK_DOBAVIT_GOLOS

    def skazat(self, tekst: str) -> None:
        """Произносит текст и ждёт, пока договорит. Ошибки не выпускает наружу."""
        if not self.est_golos or not tekst.strip():
            return
        try:
            self.dvizhok.skazat(tekst)
        except Exception as oshibka:
            zhurnal.error("Голос не смог сказать фразу: %s", type(oshibka).__name__)
