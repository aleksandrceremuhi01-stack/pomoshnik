"""Заглушка для систем, которые помощник не поддерживает (например, Linux).

Нужна только для автоматических проверок в облаке. Пользователям эта версия не выдаётся.
"""

NAZVANIE = "неподдерживаемая система"
KOMPYUTER = ""  # неизвестно — ничего не говорим GigaChat


class NetRusskogoGolosa(Exception):
    """В системе нет ни одного русского голоса."""


class TihijGolos:
    """«Голос», который ничего не произносит, а только запоминает, что должен был сказать."""

    imya = "тихий голос для проверок"

    def __init__(self, skorost: float = 1.0, nazvanie: str = ""):
        self.skazano: list[str] = []

    def skazat(self, tekst: str) -> None:
        self.skazano.append(tekst)


def sozdat_golos(skorost: float, nazvanie: str = ""):
    return TihijGolos(skorost, nazvanie)


KAK_DOBAVIT_GOLOS = "Не нашёл русский голос."
