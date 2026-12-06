"""Правила безопасности «рук». Их проверяет программа, а не нейросеть.

Здесь:
- какие папки можно трогать и защита от обходных путей («..», ярлыки, ссылки на другие папки);
- какие файлы можно открывать (только документы, фото, музыка и видео — никаких программ);
- поиск паролей, кодов и номеров карт в тексте;
- проверка адреса сайта;
- как понять ответ «да» или «нет».
"""

import re
from pathlib import Path
from urllib.parse import quote_plus, urlsplit


class ZapreshchennyjPut(Exception):
    """Файл вне разрешённых папок или путь подозрительный."""


# ---------------- Папки ----------------

def vnutri(put: Path, koren: Path) -> bool:
    try:
        put.relative_to(koren)
        return True
    except ValueError:
        return False


def proverit_put(put, korni) -> Path:
    """Возвращает настоящий путь файла, если он внутри одной из разрешённых папок.

    Иначе — ошибка ZapreshchennyjPut. Ссылки (симлинки, ярлыки папок) раскрываются,
    поэтому ссылка, ведущая наружу, тоже не пройдёт.
    """
    put = Path(put)
    if not put.is_absolute():
        raise ZapreshchennyjPut("путь не полный")
    if ".." in put.parts:
        raise ZapreshchennyjPut("в пути есть «..»")
    nastoyashchij = put.resolve(strict=False)
    for koren in korni:
        koren = Path(koren).resolve(strict=False)
        if nastoyashchij != koren and vnutri(nastoyashchij, koren):
            # Скрытые файлы и папки (начинаются с точки) не трогаем
            otnositelnyj = nastoyashchij.relative_to(koren)
            if any(chast.startswith(".") for chast in otnositelnyj.parts):
                raise ZapreshchennyjPut("скрытый файл")
            return nastoyashchij
        if nastoyashchij == koren:
            return nastoyashchij
    raise ZapreshchennyjPut("вне разрешённых папок")


# ---------------- Какие файлы можно открывать ----------------

# Только документы, фото, музыка и видео. Программы, скрипты, ярлыки и установщики
# открыть нельзя: открыть их — всё равно что запустить.
MOZHNO_OTKRYVAT = {
    # документы
    ".txt", ".docx", ".doc", ".rtf", ".odt", ".pdf", ".xlsx", ".xls", ".ods", ".pptx", ".ppt",
    ".pages", ".numbers", ".key",
    # фото
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp",
    # музыка и видео
    ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".mov", ".avi", ".mkv", ".wmv", ".m4v",
}
# Документы, которые помощник умеет читать и менять сам
MOZHNO_CHITAT = {".txt", ".docx"}
STARYJ_WORD = ".doc"


def mozhno_otkryt(put: Path) -> bool:
    return put.is_dir() or put.suffix.lower() in MOZHNO_OTKRYVAT


# ---------------- Пароли, коды, карты ----------------

# Номер карты: 13–19 цифр подряд, можно через пробелы или дефисы
NOMER_KARTY = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
# Слова, после которых обычно идёт что-то секретное
SEKRETNYE_SLOVA = re.compile(
    r"парол|пин[- ]?код|\bpin\b|cvv|cvc|код\w* из (?:смс|sms|сообщени)|код\w* подтвержд|"
    r"кодово\w* слов|паспорт|снилс|\bинн\b|password|логин",
    re.IGNORECASE,
)


def est_sekrety(tekst: str) -> bool:
    """Есть ли в тексте пароль, код, номер карты или паспортные данные."""
    return bool(NOMER_KARTY.search(tekst or "") or SEKRETNYE_SLOVA.search(tekst or ""))


def skryt_sekrety(tekst: str) -> str:
    """Прячет номера карт и строки с паролями, чтобы не читать их вслух и не отправлять в интернет."""
    tekst = NOMER_KARTY.sub("[номер скрыт]", tekst or "")
    stroki = []
    for stroka in tekst.splitlines():
        if SEKRETNYE_SLOVA.search(stroka):
            stroka = "[строка скрыта: там пароль или личные данные]"
        stroki.append(stroka)
    return "\n".join(stroki)


# ---------------- Сайты ----------------

POISK_YANDEKSA = "https://yandex.ru/search/?text="
ADRES_SAJTA = re.compile(r"^[a-z0-9а-яё]([a-z0-9а-яё-]*[a-z0-9а-яё])?(\.[a-z0-9а-яё]([a-z0-9а-яё-]*[a-z0-9а-яё])?)+$")


class PlohojAdres(Exception):
    """Адрес сайта странный или опасный."""


def adres_sajta(adres: str) -> str:
    """Проверяет адрес и возвращает полный адрес https://… Только обычные сайты."""
    adres = (adres or "").strip()
    if not adres or len(adres) > 300 or any(b.isspace() for b in adres):
        raise PlohojAdres("пустой или странный адрес")
    if "://" not in adres:
        adres = "https://" + adres
    try:
        chasti = urlsplit(adres)
        port = chasti.port
        imya = (chasti.hostname or "").lower()
    except ValueError:
        raise PlohojAdres("непонятный адрес") from None
    if chasti.scheme not in ("http", "https"):
        raise PlohojAdres("не сайт")
    if chasti.username or chasti.password or port:
        raise PlohojAdres("адрес с паролем или портом")
    if not ADRES_SAJTA.match(imya) or imya in ("localhost",) or re.match(r"^[\d.]+$", imya):
        raise PlohojAdres("непонятное имя сайта")
    return adres


def adres_poiska(zapros: str) -> str:
    return POISK_YANDEKSA + quote_plus(zapros.strip())


# ---------------- Ответ «да» или «нет» ----------------

DA = {"да", "ага", "угу", "давай", "давайте", "конечно", "хорошо", "можно", "делай", "делайте",
      "согласен", "согласна", "верно", "правильно", "ладно", "открывай", "открывайте", "пожалуйста",
      "разумеется", "точно", "именно"}
NET = {"нет", "не", "неа", "отмена", "отмени", "отменить", "стоп", "стой", "погоди", "подожди",
       "передумал", "передумала", "никак", "ненадо", "нельзя"}


def ponyat_otvet(tekst: str) -> bool:
    """True — человек сказал «да». Всё остальное (нет, непонятно, тишина) — False.

    Если в ответе есть хоть одно «нет»-слово, это «нет»: «да нет», «нет, не надо».
    """
    slova = re.findall(r"[а-яё]+", (tekst or "").lower().replace("ё", "е"))
    if not slova:
        return False
    if any(s in NET for s in slova):
        return False
    return any(s in DA for s in slova)
