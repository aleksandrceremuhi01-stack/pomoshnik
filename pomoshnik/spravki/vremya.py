"""Дата и время — прямо с часов компьютера, без интернета и без GigaChat."""

from datetime import datetime

MESYACY = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
           "октября", "ноября", "декабря"]
DNI_NEDELI = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
# «в понедельник», «во вторник», «в среду» — как сказать про день недели
V_DEN = ["в понедельник", "во вторник", "в среду", "в четверг", "в пятницу", "в субботу", "в воскресенье"]


def slovo_po_chislu(chislo: int, odin: str, dva: str, pyat: str) -> str:
    """1 градус, 2 градуса, 5 градусов — правильное окончание для числа."""
    n = abs(int(chislo)) % 100
    if 11 <= n <= 19:
        return pyat
    n %= 10
    if n == 1:
        return odin
    if 2 <= n <= 4:
        return dva
    return pyat


def data_slovami(moment: datetime, s_godom: bool = True) -> str:
    """6 декабря 2026 года"""
    tekst = f"{moment.day} {MESYACY[moment.month - 1]}"
    return f"{tekst} {moment.year} года" if s_godom else tekst


def skolko_vremeni(moment: datetime | None = None) -> str:
    moment = moment or datetime.now()
    chasy = f"{moment.hour} {slovo_po_chislu(moment.hour, 'час', 'часа', 'часов')}"
    if moment.minute == 0:
        return f"Сейчас ровно {chasy}."
    minuty = f"{moment.minute} {slovo_po_chislu(moment.minute, 'минута', 'минуты', 'минут')}"
    return f"Сейчас {chasy} {minuty}."


def kakoe_segodnya(moment: datetime | None = None) -> str:
    moment = moment or datetime.now()
    return f"Сегодня {DNI_NEDELI[moment.weekday()]}, {data_slovami(moment)}."


def dlya_gigachat(moment: datetime | None = None) -> str:
    """Короткая строка в инструкцию GigaChat, чтобы он знал, какое сегодня число (около 15 токенов)."""
    moment = moment or datetime.now()
    return f" Сейчас {DNI_NEDELI[moment.weekday()]}, {data_slovami(moment)}, {moment:%H:%M}."
