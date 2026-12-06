"""Курсы валют Центробанка России (официальная страница XML_daily.asp, бесплатно).

Перед продажей программы уточнить у юриста условия использования данных ЦБ (на странице не указаны).
"""

import time
import xml.etree.ElementTree as ET
from datetime import datetime

from pomoshnik.spravki.internet import Internet, OshibkaSeti
from pomoshnik.spravki.vremya import data_slovami, slovo_po_chislu

ADRES = "https://www.cbr.ru/scripts/XML_daily.asp"
HRANIT_SEK = 3600  # курс меняется раз в день, чаще часа не спрашиваем

# Как люди называют валюту → её код у ЦБ
VALYUTY = {
    "доллар": "USD", "бакс": "USD", "евро": "EUR", "юан": "CNY", "китайск": "CNY",
    "фунт": "GBP", "тенге": "KZT", "белорусск": "BYN", "иен": "JPY", "йен": "JPY",
    "турецк": "TRY", "франк": "CHF",
}
OSNOVNYE = ["USD", "EUR", "CNY"]


def rubli_slovami(summa: float) -> str:
    """83.3782 → «83 рубля 38 копеек»"""
    kopejki_vsego = round(summa * 100)
    rubli, kopejki = divmod(kopejki_vsego, 100)
    tekst = f"{rubli} {slovo_po_chislu(rubli, 'рубль', 'рубля', 'рублей')}"
    if kopejki:
        tekst += f" {kopejki} {slovo_po_chislu(kopejki, 'копейка', 'копейки', 'копеек')}"
    return tekst


def razobrat(soderzhimoe: bytes) -> tuple[datetime, dict]:
    """Разбирает ответ ЦБ: дата курса и {код: (название, номинал, курс)}."""
    try:
        koren = ET.fromstring(soderzhimoe)  # кодировку windows-1251 берёт из первой строки файла
        data = datetime.strptime(koren.attrib["Date"], "%d.%m.%Y")
        valyuty = {}
        for v in koren.iter("Valute"):
            kod = (v.findtext("CharCode") or "").strip()
            nominal = int(v.findtext("Nominal") or "1")
            kurs = float((v.findtext("Value") or "").replace(",", "."))
            valyuty[kod] = ((v.findtext("Name") or kod).strip(), nominal, kurs)
    except (ET.ParseError, KeyError, ValueError) as oshibka:
        raise OshibkaSeti("непонятный ответ ЦБ") from oshibka
    return data, valyuty


class Kursy:
    def __init__(self, internet: Internet):
        self.internet = internet
        self._zapas = None  # (когда скачали, дата, валюты)

    def _dannye(self):
        if self._zapas and time.monotonic() - self._zapas[0] < HRANIT_SEK:
            return self._zapas[1], self._zapas[2]
        data, valyuty = razobrat(self.internet.poluchit(ADRES).content)
        self._zapas = (time.monotonic(), data, valyuty)
        return data, valyuty

    def skazat(self, kody: list[str]) -> str:
        """Готовая фраза: «Курс Центробанка на 5 декабря: Доллар США — 83 рубля 38 копеек.»"""
        data, valyuty = self._dannye()
        chasti = []
        for kod in kody or OSNOVNYE:
            if kod not in valyuty:
                continue
            nazvanie, nominal, kurs = valyuty[kod]
            nazvanie = nazvanie[:1].lower() + nazvanie[1:]  # «доллар США», «евро» — внутри предложения
            if nominal == 1:
                chasti.append(f"{nazvanie} — {rubli_slovami(kurs)}")
            else:
                chasti.append(f"{nazvanie}, за {nominal} — {rubli_slovami(kurs)}")
        if not chasti:
            return "Такой валюты нет в курсах Центробанка."
        return f"Курс Центробанка на {data_slovami(data, s_godom=False)}: " + ", ".join(chasti) + "."


def kody_iz_teksta(tekst: str) -> list[str]:
    """Какие валюты названы во фразе: «курс доллара и евро» → ["USD", "EUR"]."""
    slova = tekst.lower().replace("ё", "е").split()
    kody = []
    for slovo, kod in VALYUTY.items():
        if any(s.startswith(slovo) for s in slova) and kod not in kody:
            kody.append(kod)
    return kody
