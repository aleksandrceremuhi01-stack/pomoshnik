"""Погода от Норвежского метеоинститута (MET Norway, api.met.no, Locationforecast 2.0).

Условия (проверено 6.12.2026): бесплатно, в том числе для платных программ; данные под
лицензией CC BY 4.0 — указываем источник «MET Norway» в описании программы. Обязательно:
User-Agent с контактом, не больше 4 знаков после запятой в координатах, не спрашивать
повторно, пока не наступило время из заголовка Expires (и спрашивать с If-Modified-Since).
"""

import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from pomoshnik.spravki.internet import Internet, OshibkaSeti
from pomoshnik.spravki.vremya import MESYACY, V_DEN, slovo_po_chislu

ADRES = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
HRANIT_SEK = 1800  # если сайт не сказал, сколько хранить прогноз, — полчаса

PROSTAYA_POGODA = {"clearsky": "ясно", "fair": "малооблачно", "partlycloudy": "переменная облачность",
                   "cloudy": "пасмурно", "fog": "туман"}
OSADKI = {"rain": "дождь", "sleet": "мокрый снег", "snow": "снег"}


def opisanie(kod: str) -> str:
    """Код погоды MET → слова: «lightsnowshowers_day» → «небольшой снег»."""
    kod = (kod or "").split("_")[0]
    if kod in PROSTAYA_POGODA:
        return PROSTAYA_POGODA[kod]
    groza = "andthunder" in kod
    kod = kod.replace("andthunder", "").removesuffix("showers")
    sila = ""
    if kod.startswith("light"):
        sila, kod = "небольшой ", kod[len("light"):]
    elif kod.startswith("heavy"):
        sila, kod = "сильный ", kod[len("heavy"):]
    if kod not in OSADKI:
        return ""
    return sila + OSADKI[kod] + (" с грозой" if groza else "")


def est_osadki(kod: str) -> bool:
    return any(slovo in (kod or "") for slovo in OSADKI) or "thunder" in (kod or "")


def temperatura(t: float, so_slovom: bool = True) -> str:
    """-18.4 → «минус 18 градусов»"""
    n = int(round(t))
    if n == 0:
        chislo = "ноль"
    else:
        chislo = ("минус " if n < 0 else "плюс ") + str(abs(n))
    if not so_slovom:
        return chislo
    return f"{chislo} {slovo_po_chislu(abs(n), 'градус', 'градуса', 'градусов')}"


def temperatura_ot_do(nizhe: float, vyshe: float) -> str:
    if int(round(nizhe)) == int(round(vyshe)):
        return "около " + temperatura(nizhe)
    return f"от {temperatura(nizhe, so_slovom=False)} до {temperatura(vyshe)}"


def veter(skorost: float) -> str:
    n = int(round(skorost))
    metrov = slovo_po_chislu(n, "метр", "метра", "метров")
    if n >= 10:
        return f" Сильный ветер, {n} {metrov} в секунду."
    if n >= 6:
        return f" Ветер {n} {metrov} в секунду."
    return ""


@dataclass
class Tochka:
    vremya: datetime     # местное время компьютера
    temp: float
    veter: float
    kod: str             # код погоды на ближайший час (или 6 часов)


def tochki(dannye: dict) -> list[Tochka]:
    rezultat = []
    for t in (dannye.get("properties") or {}).get("timeseries") or []:
        try:
            vremya = datetime.fromisoformat(t["time"].replace("Z", "+00:00")).astimezone()
            d = t["data"]
            detali = d["instant"]["details"]
            blok = d.get("next_1_hours") or d.get("next_6_hours") or d.get("next_12_hours") or {}
            rezultat.append(Tochka(vremya, float(detali["air_temperature"]), float(detali.get("wind_speed", 0)),
                                   (blok.get("summary") or {}).get("symbol_code", "")))
        except (KeyError, TypeError, ValueError):
            continue
    return rezultat


def chashche_vsego(kody: list[str]) -> str:
    """Самая частая погода за день; если были осадки — говорим про осадки."""
    s_osadkami = [opisanie(k) for k in kody if est_osadki(k) and opisanie(k)]
    vse = s_osadkami or [opisanie(k) for k in kody if opisanie(k)]
    return Counter(vse).most_common(1)[0][0] if vse else ""


def svodka(dannye: dict, gorod: str, cherez_dnej: int = 0, seychas: datetime | None = None) -> str:
    """Готовая фраза о погоде на сегодня (cherez_dnej=0), завтра (1) и т. д."""
    seychas = seychas or datetime.now().astimezone()
    vse = tochki(dannye)
    if not vse:
        raise OshibkaSeti("пустой прогноз")
    if cherez_dnej <= 0:
        tek = min(vse, key=lambda p: abs((p.vremya - seychas).total_seconds()))
        opis = opisanie(tek.kod)
        tekst = f"Сейчас в городе {gorod} {temperatura(tek.temp)}" + (f", {opis}." if opis else ".")
        ostatok = [p for p in vse if p.vremya > tek.vremya and p.vremya.date() == seychas.date()]
        if ostatok and not est_osadki(tek.kod):
            pozzhe = chashche_vsego([p.kod for p in ostatok if est_osadki(p.kod)])
            if pozzhe:
                tekst += f" Позже {pozzhe}."
        if ostatok:
            temp = [p.temp for p in ostatok]
            if max(temp) - min(temp) >= 3:
                tekst += f" До конца дня {temperatura_ot_do(min(temp), max(temp))}."
        return tekst + veter(tek.veter)

    den = (seychas + timedelta(days=cherez_dnej)).date()
    za_den = [p for p in vse if p.vremya.date() == den]
    if not za_den:
        dnej = (vse[-1].vremya.date() - seychas.date()).days
        return f"Прогноз погоды есть только на {dnej} {slovo_po_chislu(dnej, 'день', 'дня', 'дней')} вперёд."
    if cherez_dnej == 1:
        kogda = "Завтра"
    elif cherez_dnej == 2:
        kogda = "Послезавтра"
    else:
        kogda = f"{V_DEN[den.weekday()].capitalize()}, {den.day} {MESYACY[den.month - 1]},"
    temp = [p.temp for p in za_den]
    dnem = [p for p in za_den if 9 <= p.vremya.hour <= 20] or za_den
    opis = chashche_vsego([p.kod for p in za_den if est_osadki(p.kod)] or [p.kod for p in dnem])
    tekst = f"{kogda} в городе {gorod} {temperatura_ot_do(min(temp), max(temp))}" + (f", {opis}." if opis else ".")
    return tekst + veter(max(p.veter for p in za_den))


class Pogoda:
    def __init__(self, internet: Internet):
        self.internet = internet
        self._zapas = {}  # (широта, долгота) → (до какого времени верить, Last-Modified, данные)

    def prognoz(self, lat: float, lon: float) -> dict:
        # 2 знака после запятой — это около километра: точнее для погоды не нужно,
        # и так меньше повторных запросов (правила MET разрешают не больше 4 знаков)
        klyuch = (round(lat, 2), round(lon, 2))
        zapis = self._zapas.get(klyuch)
        if zapis and time.time() < zapis[0]:
            return zapis[2]
        zagolovki = {"If-Modified-Since": zapis[1]} if zapis and zapis[1] else None
        otvet = self.internet.poluchit(ADRES, {"lat": f"{klyuch[0]:.2f}", "lon": f"{klyuch[1]:.2f}"}, zagolovki)
        if otvet.status_code == 304 and zapis:
            dannye = zapis[2]
        else:
            try:
                dannye = otvet.json()
            except ValueError as oshibka:
                raise OshibkaSeti("не JSON") from oshibka
        do_kakogo = time.time() + HRANIT_SEK
        try:
            do_kakogo = parsedate_to_datetime(otvet.headers["Expires"]).timestamp()
        except (KeyError, TypeError, ValueError):
            pass
        self._zapas[klyuch] = (do_kakogo, otvet.headers.get("Last-Modified"), dannye)
        return dannye


def pro_zont(dannye: dict, cherez_dnej: int = 0, seychas: datetime | None = None) -> str:
    """Прямой ответ на «нужен ли зонт»: человеку не надо догадываться по слову «пасмурно»."""
    seychas = seychas or datetime.now().astimezone()
    den = (seychas + timedelta(days=max(cherez_dnej, 0))).date()
    kody = [p.kod for p in tochki(dannye)
            if p.vremya.date() == den and (cherez_dnej > 0 or p.vremya >= seychas - timedelta(hours=1))]
    dozhd = [k for k in kody if any(s in k for s in ("rain", "sleet", "thunder"))]
    if dozhd:
        return f"Зонт лучше взять: ожидается {chashche_vsego(dozhd)}."
    sneg = [k for k in kody if "snow" in k]
    if sneg:
        return f"Дождя не будет, зонт не нужен, но ожидается {chashche_vsego(sneg)}."
    return "Зонт не понадобится: осадков не ожидается."
