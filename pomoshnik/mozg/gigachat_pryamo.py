"""Прямое подключение к GigaChat по ключу (бесплатный режим для физлиц).

ТОЛЬКО для разработки и проверки: бесплатный режим нельзя использовать для продажи
и нельзя отдавать ключ другим людям. Для продажи будет подключение через свой сервер.

Используем официальную библиотеку gigachat (лицензия MIT): она сама меняет ключ
на токен доступа и обновляет его каждые 30 минут.
Проверку сертификатов НЕ отключаем: подключаем сертификат Минцифры из папки certs.
"""

import logging
import uuid
from pathlib import Path

from pomoshnik.mozg import OshibkaMozga, OtvetModeli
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
            # Номер сессии (случайный, без личных данных): GigaChat запоминает начало разговора
            # (инструкцию и описание функций), и повторно эти токены не оплачиваются
            session_id=str(uuid.uuid4()),
        )

    def sprosit(self, soobshcheniya: list[dict], funkcii: list[dict] | None = None) -> OtvetModeli:
        """Отправляет разговор (и, если есть, описание действий) и возвращает ответ модели."""
        from gigachat.models import Chat, Function, FunctionCall, Messages

        def soobshchenie(s: dict) -> Messages:
            dannye = {"role": s["role"], "content": s.get("content", "")}
            if s.get("function_call"):
                dannye["function_call"] = FunctionCall(**s["function_call"])
            if s.get("functions_state_id"):
                dannye["functions_state_id"] = s["functions_state_id"]
            if s.get("name"):
                dannye["name"] = s["name"]
            return Messages(**dannye)

        zapros = {"model": self.model, "messages": [soobshchenie(s) for s in soobshcheniya]}
        if funkcii:
            zapros["functions"] = [Function.model_validate(f) for f in funkcii]
            zapros["function_call"] = "auto"
        try:
            otvet = self.klient.chat(Chat(**zapros))
        except Exception as oshibka:
            # В журнал — только вид ошибки и код, без содержимого (там может быть лишнее)
            zhurnal.error(
                "Ошибка GigaChat: %s %s", type(oshibka).__name__, getattr(oshibka, "status_code", "")
            )
            raise perevesti_oshibku(oshibka) from None

        rezultat = OtvetModeli()
        if otvet.choices:
            s = otvet.choices[0].message
            rezultat.tekst = s.content or ""
            if s.function_call:
                rezultat.funkciya = {"name": s.function_call.name, "arguments": s.function_call.arguments or {}}
            rezultat.functions_state_id = s.functions_state_id
        if otvet.usage:
            rezultat.tokeny = {
                "zapros": otvet.usage.prompt_tokens,
                "otvet": otvet.usage.completion_tokens,
                # По документации кэш не оплачивается и уже вычтен, но замер 7.12.2026 показал,
                # что total_tokens = запрос + ответ (кэш не вычтен). Поэтому пишем в журнал оба числа.
                "vsego": otvet.usage.total_tokens,
                "iz_kesha": otvet.usage.precached_prompt_tokens or 0,
            }
        return rezultat
