"""Справки из русской Википедии: короткое начало статьи и координаты городов.

Условия (проверено 6.12.2026): бесплатно, нужен User-Agent с контактом, не больше 200 запросов
в минуту и не больше 3 одновременно (у нас — по одному). Тексты Википедии — CC BY-SA:
пересказывая, говорим, что это из Википедии.
"""

import re

from pomoshnik.spravki.internet import Internet, OshibkaSeti

ADRES = "https://ru.wikipedia.org/w/api.php"
MAKS_TEKST = 1200       # столько букв статьи просим у Википедии
MAKS_VSLUH = 400        # столько букв читаем вслух (2–3 предложения)
# Значки, которые голос прочитает неправильно
EDINICY = {"км²": "квадратных километров", "км³": "кубических километров", "м²": "квадратных метров",
           "°C": " градусов", "°С": " градусов", "%": " процентов", "²": "", "³": ""}

# Слова в кратком описании статьи, по которым видно, что это населённый пункт
NASELENNYJ_PUNKT = re.compile(
    r"город|село|сел[оа] |посёлок|поселок|деревня|станица|хутор|аул|столица|населённый пункт|агрогородок",
    re.IGNORECASE)


class Vikipediya:
    def __init__(self, internet: Internet):
        self.internet = internet

    def _iskat(self, zapros: str, skolko: int, svojstva: str, dop: dict | None = None) -> list[dict]:
        parametry = {
            "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
            "generator": "search", "gsrsearch": zapros, "gsrlimit": str(skolko), "prop": svojstva,
            **(dop or {}),
        }
        try:
            dannye = self.internet.poluchit(ADRES, parametry).json()
        except ValueError as oshibka:
            raise OshibkaSeti("не JSON") from oshibka
        stranicy = (dannye.get("query") or {}).get("pages") or []
        # Википедия отдаёт страницы не по порядку: порядок поиска — в поле index
        return sorted(stranicy, key=lambda s: s.get("index", 999))

    def spravka(self, zapros: str) -> dict | None:
        """Начало самой подходящей статьи: {"nazvanie", "tekst"} или None, если ничего нет."""
        zapros = (zapros or "").strip()[:200]
        if not zapros:
            return None
        stranicy = self._iskat(zapros, 1, "extracts", {
            "exintro": "1", "explaintext": "1", "exchars": str(MAKS_TEKST)})
        for s in stranicy:
            tekst = ochistit(s.get("extract") or "")
            if tekst:
                return {"nazvanie": s.get("title", ""), "tekst": tekst}
        return None

    def najti_gorod(self, nazvanie: str) -> dict | None:
        """Город по названию в любом падеже («в Бердске» тоже найдётся).

        Возвращает {"gorod": "Бердск", "lat": 54.75, "lon": 83.1} или None.
        """
        nazvanie = (nazvanie or "").strip()[:80]
        if not nazvanie:
            return None
        stranicy = self._iskat(nazvanie, 5, "coordinates|description")
        for s in stranicy:
            koordinaty = [k for k in (s.get("coordinates") or []) if k.get("globe", "earth") == "earth"]
            if koordinaty and NASELENNYJ_PUNKT.search(s.get("description") or ""):
                k = koordinaty[0]
                return {"gorod": korotkoe_nazvanie(s.get("title", "")),
                        "lat": round(float(k["lat"]), 4), "lon": round(float(k["lon"]), 4)}
        return None


def korotkoe_nazvanie(nazvanie: str) -> str:
    """«Королёв (город)» → «Королёв»"""
    return re.sub(r"\s*\(.*?\)\s*", " ", nazvanie).strip()


def ochistit(tekst: str) -> str:
    """Убирает знаки ударения и лишние пробелы — так короче и лучше читается вслух."""
    tekst = tekst.replace("́", "")
    tekst = re.sub(r"\s+", " ", tekst)
    return tekst.strip()


def dlya_chteniya(tekst: str, maks: int = MAKS_VSLUH) -> str:
    """Начало статьи, удобное для чтения вслух: без скобок с переводами и произношением
    (скобки с годами оставляем) и только целые предложения, не длиннее maks букв."""
    tekst = re.sub(r"\s*\[[^\[\]]*\]", "", tekst)        # [24] — даты по старому стилю, сноски
    tekst = re.sub(r"\s*\([^()\d]*\)", "", tekst)
    for znachok, slovami in EDINICY.items():
        tekst = tekst.replace(znachok, slovami)
    tekst = re.sub(r"\s+([,.;:])", r"\1", tekst)
    predlozheniya = re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z0-9«])", tekst.strip())
    rezultat = ""
    for p in predlozheniya:
        if p.endswith("...") or p.endswith("…"):
            break  # Википедия обрезала предложение — недоговорённое не читаем
        if rezultat and len(rezultat) + len(p) + 1 > maks:
            break
        rezultat = f"{rezultat} {p}".strip()
        if len(rezultat) > maks:
            rezultat = rezultat[:maks].rsplit(" ", 1)[0] + "."
            break
    return rezultat
