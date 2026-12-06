"""Поиск файлов и папок по описанию («письмо внуку») в разрешённых папках.

Ищем по названию, а в документах .txt и .docx — ещё и по тексту внутри.
Слова сравниваем по началу (основе), чтобы «письмо», «письма» и «письмах» совпадали.
"""

import datetime
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from pomoshnik.ruki import dokumenty
from pomoshnik.ruki.bezopasnost import MOZHNO_CHITAT, ZapreshchennyjPut, proverit_put

zhurnal = logging.getLogger(__name__)

MAKS_FAJLOV = 20000          # больше не просматриваем, чтобы не тормозить
MAKS_DOKUMENTOV_S_TEKSTOM = 200  # в стольких свежих документах ищем по тексту внутри
MAKS_RAZMER_DLYA_TEKSTA = 5 * 1024 * 1024  # большие документы внутри не читаем
MAKS_VARIANTOV = 3

MESYACY = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
           "сентября", "октября", "ноября", "декабря"]

# Слова, которые ничего не говорят о файле
LISHNIE_SLOVA = {"мой", "моя", "мое", "мои", "моё", "мою", "моего", "моих", "где", "найди", "найти",
                 "открой", "файл", "файлы", "документ", "документы", "папка", "папку", "папке",
                 "который", "которое", "которую", "это", "тот", "та", "то", "на", "в", "во", "к",
                 "по", "о", "об", "про", "для", "с", "со", "и", "или", "а", "из", "у"}


@dataclass
class Nahodka:
    put: Path
    nazvanie: str      # как назвать человеку: имя файла без расширения
    gde: str           # простыми словами, где лежит
    izmenen: str       # когда изменён, простыми словами
    papka: bool = False
    ochki: int = 0     # насколько хорошо совпало с описанием


def osnovy(tekst: str) -> list[str]:
    """Значимые слова описания, укороченные до основы."""
    slova = re.findall(r"[a-zа-яё0-9]+", (tekst or "").lower().replace("ё", "е"))
    rezultat = []
    for slovo in slova:
        if slovo in LISHNIE_SLOVA or len(slovo) < 2:
            continue
        # Отрезаем окончание: «письмо», «письма» → «пись»; короткие слова оставляем
        rezultat.append(slovo[: max(4, len(slovo) - 2)] if len(slovo) > 4 else slovo)
    return rezultat


def kogda(vremya: float, segodnya: datetime.date | None = None) -> str:
    data = datetime.date.fromtimestamp(vremya)
    segodnya = segodnya or datetime.date.today()
    if data == segodnya:
        return "сегодня"
    if data == segodnya - datetime.timedelta(days=1):
        return "вчера"
    tekst = f"{data.day} {MESYACY[data.month - 1]}"
    return tekst if data.year == segodnya.year else f"{tekst} {data.year} года"


def gde_lezhit(put: Path, korni: dict) -> str:
    """«в папке Документы» или «в папке Письма, в Документах»."""
    for nazvanie_kornya, koren in korni.items():
        koren = Path(koren).resolve()
        try:
            otn = put.parent.resolve().relative_to(koren)
        except ValueError:
            continue
        if not otn.parts:
            return f"в папке {nazvanie_kornya}"
        return f"в папке {otn.parts[-1]}, это внутри папки {nazvanie_kornya}"
    return ""


def _obojti(korni: dict):
    """Все файлы и папки внутри разрешённых папок (без скрытых и без ссылок наружу)."""
    vsego = 0
    for koren in korni.values():
        koren = Path(koren)
        if not koren.is_dir():
            continue
        for papka, podpapki, fajly in os.walk(koren, followlinks=False):
            # Скрытые и служебные папки пропускаем
            podpapki[:] = [p for p in podpapki if not p.startswith(".") and not p.startswith("$")]
            for imya in podpapki + fajly:
                if imya.startswith(".") or imya.startswith("~$"):
                    continue
                vsego += 1
                if vsego > MAKS_FAJLOV:
                    return
                yield Path(papka) / imya


def najti(opisanie: str, korni: dict) -> list[Nahodka]:
    """До трёх лучших находок. korni: {"Документы": путь, ...}."""
    iskomye = osnovy(opisanie)
    if not iskomye:
        return []
    kandidaty = []   # (очки, время изменения, путь)
    dokumenty_dlya_teksta = []
    for put in _obojti(korni):
        try:
            put = proverit_put(put, korni.values())
            vremya = put.stat().st_mtime
        except (ZapreshchennyjPut, OSError):
            continue
        imya = put.stem if put.is_file() else put.name
        v_nazvanii = osnovy(imya.replace("_", " ").replace("-", " "))
        ochki = sum(1 for slovo in iskomye if any(n.startswith(slovo) or slovo.startswith(n) for n in v_nazvanii))
        if ochki:
            # Совпадение в названии важнее совпадения в тексте
            kandidaty.append((ochki * 10, vremya, put))
        elif put.is_file() and put.suffix.lower() in MOZHNO_CHITAT:
            dokumenty_dlya_teksta.append((vremya, put))

    # Ищем внутри самых свежих документов
    dokumenty_dlya_teksta.sort(reverse=True)
    for vremya, put in dokumenty_dlya_teksta[:MAKS_DOKUMENTOV_S_TEKSTOM]:
        try:
            if put.stat().st_size > MAKS_RAZMER_DLYA_TEKSTA:
                continue
            tekst = set(osnovy(dokumenty.prochitat(put)[:20000]))
        except Exception:
            continue
        ochki = sum(1 for slovo in iskomye if any(t.startswith(slovo) for t in tekst))
        if ochki:
            kandidaty.append((ochki, vremya, put))

    kandidaty.sort(key=lambda k: (k[0], k[1]), reverse=True)
    luchshie = kandidaty[:MAKS_VARIANTOV]
    return [
        Nahodka(
            put=put,
            nazvanie=put.stem if put.is_file() else put.name,
            gde=gde_lezhit(put, korni),
            izmenen=kogda(vremya),
            papka=put.is_dir(),
            ochki=ochki,
        )
        for ochki, vremya, put in luchshie
    ]
