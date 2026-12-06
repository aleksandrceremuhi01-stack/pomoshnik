"""Журнал: файл logs/pomoshnik.log с ошибками и действиями помощника.

В журнал не должны попадать пароли, ключи и личные данные.
Фильтр ниже на всякий случай заменяет ключ GigaChat на звёздочки, если он где-то проскочит.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pomoshnik.nastrojki import PAPKA_PROEKTA

PAPKA_ZHURNALA = PAPKA_PROEKTA / "logs"


class SkrytSekrety(logging.Filter):
    """Заменяет секретные строки (например, ключ GigaChat) на звёздочки."""

    def __init__(self, sekrety):
        super().__init__()
        # Слишком короткие строки не прячем, чтобы не испортить обычный текст
        self.sekrety = [s for s in sekrety if s and len(s) >= 8]

    def filter(self, zapis: logging.LogRecord) -> bool:
        if self.sekrety:
            tekst = zapis.getMessage()
            for s in self.sekrety:
                tekst = tekst.replace(s, "***")
            zapis.msg = tekst
            zapis.args = None
        return True


def nastroit_zhurnal(sekrety=(), papka: Path = PAPKA_ZHURNALA) -> Path:
    """Включает запись журнала в файл. Возвращает путь к файлу журнала.

    Файл не растёт бесконечно: после 1 МБ начинается новый, хранятся 3 старых.
    """
    papka.mkdir(parents=True, exist_ok=True)
    fajl = papka / "pomoshnik.log"
    obrabotchik = RotatingFileHandler(fajl, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    obrabotchik.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    obrabotchik.addFilter(SkrytSekrety(sekrety))
    kornevoj = logging.getLogger()
    kornevoj.setLevel(logging.INFO)
    # Отключаем прежний файл журнала, если он был, чтобы записи не дублировались
    for h in list(kornevoj.handlers):
        if isinstance(h, RotatingFileHandler):
            kornevoj.removeHandler(h)
            h.close()
    kornevoj.addHandler(obrabotchik)
    # Библиотека httpx пишет в журнал каждый адрес целиком, а в адресе может быть город
    # или слова вопроса. Оставляем от неё только предупреждения и ошибки.
    for imya in ("httpx", "httpcore"):
        logging.getLogger(imya).setLevel(logging.WARNING)
    return fajl
