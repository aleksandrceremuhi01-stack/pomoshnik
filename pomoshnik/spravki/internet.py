"""Связь с бесплатными источниками справок (погода, Википедия, курсы ЦБ).

Правила источников (проверено 6.12.2026):
- MET Norway и Википедия просят, чтобы программа называла себя (User-Agent) и давала контакт.
- Отправляем только то, без чего нельзя: название города или координаты, слова вопроса.
  Звук, имя человека и прочие личные данные никуда не уходят.
- Проверку сертификатов не отключаем никогда.
"""

import logging

import httpx

from pomoshnik import __version__

zhurnal = logging.getLogger(__name__)
# httpx пишет в журнал адреса целиком (с городом и словами вопроса) — это не нужно
logging.getLogger("httpx").setLevel(logging.WARNING)

# Как программа представляется сайтам: название, версия и где про неё прочитать
USER_AGENT = (f"Pomoshnik/{__version__} (+https://github.com/aleksandrceremuhi01-stack/pomoshnik) "
              f"httpx/{httpx.__version__}")

ZHDAT_SEK = 10          # дольше ждать ответа сайта нет смысла: человек ждёт голосом
MAKS_RAZMER = 2_000_000  # больше двух мегабайт справка весить не может


class OshibkaSeti(Exception):
    """Сайт не ответил или ответил ошибкой. Человеку скажем спокойную фразу."""


class Internet:
    """Скачивает страницы. В тестах вместо настоящего интернета подставляется transport."""

    def __init__(self, transport=None):
        self.klient = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=ZHDAT_SEK,
            follow_redirects=True,
            transport=transport,
        )

    def poluchit(self, adres: str, parametry: dict | None = None, zagolovki: dict | None = None) -> httpx.Response:
        """Возвращает ответ сайта (код 200 или 304). Иначе — OshibkaSeti."""
        if not adres.startswith("https://"):
            raise OshibkaSeti("только https")
        try:
            otvet = self.klient.get(adres, params=parametry, headers=zagolovki)
        except httpx.HTTPError as oshibka:
            # В журнал — только вид ошибки и сайт, без слов вопроса
            zhurnal.warning("Сайт %s не ответил: %s", httpx.URL(adres).host, type(oshibka).__name__)
            raise OshibkaSeti(type(oshibka).__name__) from oshibka
        if otvet.status_code not in (200, 203, 304):
            zhurnal.warning("Сайт %s ответил кодом %s", otvet.url.host, otvet.status_code)
            raise OshibkaSeti(str(otvet.status_code))
        if len(otvet.content) > MAKS_RAZMER:
            raise OshibkaSeti("слишком большой ответ")
        return otvet
