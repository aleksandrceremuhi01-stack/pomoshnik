"""Прямое подключение к GigaChat по ключу (бесплатный режим для физлиц).

ТОЛЬКО для разработки и проверки: бесплатный режим нельзя использовать для продажи
и нельзя отдавать ключ другим людям. Для продажи будет подключение через свой сервер.

Используем официальную библиотеку gigachat (лицензия MIT): она сама меняет ключ
на токен доступа и обновляет его каждые 30 минут.
Проверку сертификатов НЕ отключаем: подключаем сертификат Минцифры из папки certs.
"""

import logging
from pathlib import Path

from pomoshnik.mozg import OshibkaMozga
from pomoshnik.nastrojki import PAPKA_PROEKTA

zhurnal = logging.getLogger(__name__)

SCOPE = "GIGACHAT_API_PERS"  # версия API для физлиц
FAJL_SERTIFIKATA = PAPKA_PROEKTA / "certs" / "russian_trusted_root_ca_pem.crt"
OZHIDANIE_SEK = 30  # сколько ждать ответа, потом «нет связи»


def perevesti_oshibku(oshibka: Exception) -> OshibkaMozga:
    """Превращает техническую ошибку в понятную: какую фразу сказать человеку."""
    import httpx
    from gigachat import exceptions as e

    if isinstance(oshibka, e.AuthenticationError):
        return OshibkaMozga("klyuch")
    if isinstance(oshibka, e.RateLimitError):
        return OshibkaMozga("zanyat")
    if isinstance(oshibka, e.ResponseError) and oshibka.status_code == 402:
        return OshibkaMozga("zakonchilos")
    if isinstance(oshibka, e.ForbiddenError):
        return OshibkaMozga("klyuch")
    if isinstance(oshibka, (httpx.TransportError, TimeoutError, ConnectionError)):
        return OshibkaMozga("net_svyazi")
    return OshibkaMozga("oshibka")


class PodklyuchenieGigaChat:
    """Отправляет сообщения в GigaChat и возвращает (текст ответа, сколько токенов ушло)."""

    def __init__(self, klyuch: str, model: str, fajl_sertifikata: Path = FAJL_SERTIFIKATA):
        from gigachat import GigaChat

        if not fajl_sertifikata.is_file():
            zhurnal.error("Нет файла сертификата Минцифры: %s", fajl_sertifikata.name)
        self.model = model
        self.klient = GigaChat(
            credentials=klyuch,
            scope=SCOPE,
            model=model,
            ca_bundle_file=str(fajl_sertifikata),
            verify_ssl_certs=True,   # проверку сертификатов не отключаем
            timeout=OZHIDANIE_SEK,
            max_retries=0,           # повторять не будем: человек просто попросит ещё раз
        )

    def sprosit(self, soobshcheniya: list[dict]) -> tuple[str, dict]:
        from gigachat.models import Chat, Messages

        zapros = Chat(
            model=self.model,
            messages=[Messages(role=s["role"], content=s["content"]) for s in soobshcheniya],
        )
        try:
            otvet = self.klient.chat(zapros)
        except Exception as oshibka:
            # В журнал — только вид ошибки и код, без содержимого (там может быть лишнее)
            zhurnal.error(
                "Ошибка GigaChat: %s %s", type(oshibka).__name__, getattr(oshibka, "status_code", "")
            )
            raise perevesti_oshibku(oshibka) from None
        tekst = otvet.choices[0].message.content if otvet.choices else ""
        tokeny = {}
        if otvet.usage:
            tokeny = {
                "zapros": otvet.usage.prompt_tokens,
                "otvet": otvet.usage.completion_tokens,
                "vsego": otvet.usage.total_tokens,
            }
        return tekst, tokeny
