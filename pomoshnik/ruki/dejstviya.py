"""Семь разрешённых действий и их описание для GigaChat.

GigaChat только ВЫБИРАЕТ действие и его подробности. Выполняет действие эта программа,
и она же проверяет все правила безопасности (раздел 6 ТЗ):
- создать, изменить файл и открыть сайт — только после «да» человека;
- перед изменением — копия файла;
- только разрешённые папки, только документы/фото/музыка/видео;
- никаких паролей, кодов и номеров карт;
- удалять, перемещать, переименовывать и запускать программы здесь нечем.
"""

import logging
import re
from pathlib import Path

from pomoshnik.ruki import dokumenty
from pomoshnik.ruki.bezopasnost import (
    MOZHNO_CHITAT,
    STARYJ_WORD,
    PlohojAdres,
    ZapreshchennyjPut,
    adres_poiska,
    adres_sajta,
    est_sekrety,
    mozhno_otkryt,
    proverit_put,
    skryt_sekrety,
)
from pomoshnik.ruki.kopii import Kopii
from pomoshnik.ruki.poisk import Nahodka, najti

zhurnal = logging.getLogger(__name__)

MAKS_VSLUH = 6000       # столько букв читаем вслух за раз
MAKS_DLYA_PERESKAZA = 4000  # столько букв отправляем GigaChat для пересказа (экономия токенов)
MAKS_NAZVANIE = 80

FRAZY_RUK = {
    "otmeneno": "Хорошо, ничего не делаю.",
    "prochital": "Это всё.",
    "prochital_nachalo": "Я прочитал начало, документ очень длинный.",
    "sekrety": "Я не записываю и не ищу пароли, коды и данные карт. Если нужно, попросите помочь родных.",
}

# ---------------- Описание действий для GigaChat ----------------
# Названия — только латиницей (так требует GigaChat). Описания короткие и понятные.

_STATUS = {"type": "string", "description": "gotovo — сделано; ne_najdeno — не нашёл; neskolko — нашлось несколько, "
           "спроси, какой нужен; nelzya — так нельзя; oshibka — не получилось"}
_SOOBSHENIE = {"type": "string", "description": "Пояснение, что произошло"}
_VARIANTY = {"type": "array", "description": "Найденные файлы и папки (до трёх)", "items": {"type": "object", "properties": {
    "nazvanie": {"type": "string"}, "gde": {"type": "string"}, "izmenen": {"type": "string"}}}}


def _otvet(**svojstva):
    return {"type": "object", "properties": {"status": _STATUS, "soobshenie": _SOOBSHENIE, **svojstva}}


FAJL = {"type": "string", "description": "Название файла или папки или его описание, например «письмо внуку»"}

FUNKCII = [
    {
        "name": "najti_fajl",
        "description": "Найти файл или папку на компьютере по описанию: по названию и по тексту внутри. "
                       "Вызывай, когда человек спрашивает, где файл, или точное название неизвестно. "
                       "В ответе назови человеку название, где лежит и когда изменён.",
        "parameters": {"type": "object", "properties": {
            "opisanie": {"type": "string", "description": "Слова из названия или содержания, например «письмо внуку»"}},
            "required": ["opisanie"]},
        "few_shot_examples": [
            {"request": "Где моё письмо внуку?", "params": {"opisanie": "письмо внуку"}},
            {"request": "Найди, где у меня фотографии с дачи", "params": {"opisanie": "фото дача"}},
            {"request": "Куда-то пропал рецепт пирога с капустой", "params": {"opisanie": "рецепт пирога с капустой"}},
        ],
        "return_parameters": _otvet(najdeno=_VARIANTY),
    },
    {
        "name": "otkryt_fajl",
        "description": "Открыть файл или папку обычной программой: документ в Word, фото в просмотре, папку в окне. "
                       "Только открыть: чтобы дописать или исправить текст, используй izmenit_dokument.",
        "parameters": {"type": "object", "properties": {"fajl": FAJL}, "required": ["fajl"]},
        "few_shot_examples": [
            {"request": "Открой письмо внуку", "params": {"fajl": "письмо внуку"}},
            {"request": "Покажи мне папку с фотографиями", "params": {"fajl": "фотографии"}},
            {"request": "Открой, пожалуйста, второй", "params": {"fajl": "название второго найденного файла"}},
        ],
        "return_parameters": _otvet(najdeno=_VARIANTY),
    },
    {
        "name": "prochitat_dokument",
        "description": "Прочитать документ вслух целиком (vsluh) или получить его текст, чтобы кратко пересказать (pereskazat).",
        "parameters": {"type": "object", "properties": {
            "fajl": FAJL,
            "kak": {"type": "string", "enum": ["vsluh", "pereskazat"], "description": "vsluh — прочитать целиком; pereskazat — кратко рассказать, о чём"}},
            "required": ["fajl", "kak"]},
        "few_shot_examples": [
            {"request": "Прочитай мне рецепт пирога", "params": {"fajl": "рецепт пирога", "kak": "vsluh"}},
            {"request": "О чём там письмо от сестры?", "params": {"fajl": "письмо от сестры", "kak": "pereskazat"}},
        ],
        "return_parameters": _otvet(tekst={"type": "string", "description": "Текст документа для пересказа"}, najdeno=_VARIANTY),
    },
    {
        "name": "sozdat_dokument",
        "description": "Создать новый документ в папке Документы: письмо, заметку, список, запись, чтобы не забыть. "
                       "Разрешение у человека программа спросит сама.",
        "parameters": {"type": "object", "properties": {
            "nazvanie": {"type": "string", "description": "Короткое название документа"},
            "tekst": {"type": "string", "description": "Текст документа со слов человека, аккуратно, с заглавными буквами и знаками "
                      "препинания. Не придумывай обращение, подпись и то, чего человек не говорил"},
            "format": {"type": "string", "enum": ["docx", "txt"], "description": "docx — документ Word, всегда по умолчанию; "
                       "txt — только если человек сам попросил простой текст"}},
            "required": ["nazvanie", "tekst"]},
        "few_shot_examples": [
            {"request": "Запиши список покупок: хлеб, молоко и яйца",
             "params": {"nazvanie": "Список покупок", "tekst": "Хлеб\nМолоко\nЯйца", "format": "docx"}},
            {"request": "Напиши письмо внуку Саше, что я соскучилась и жду в гости",
             "params": {"nazvanie": "Письмо Саше", "tekst": "Саша, я очень соскучилась. Жду тебя в гости.", "format": "docx"}},
            {"request": "Запиши, чтобы не забыть: в среду позвонить сестре",
             "params": {"nazvanie": "Напоминание", "tekst": "В среду позвонить сестре.", "format": "docx"}},
        ],
        "return_parameters": _otvet(),
    },
    {
        "name": "izmenit_dokument",
        "description": "Изменить документ .docx или .txt: заменить слова (zamenit_chto на zamenit_na) или дописать, добавить текст в конец (dopisat). "
                       "Копию и разрешение программа сделает сама.",
        "parameters": {"type": "object", "properties": {
            "fajl": FAJL,
            "zamenit_chto": {"type": "string", "description": "Какие слова заменить"},
            "zamenit_na": {"type": "string", "description": "На какие слова заменить"},
            "dopisat": {"type": "string", "description": "Что дописать в конец"}},
            "required": ["fajl"]},
        "few_shot_examples": [
            {"request": "В списке покупок замени молоко на кефир",
             "params": {"fajl": "список покупок", "zamenit_chto": "молоко", "zamenit_na": "кефир"}},
            {"request": "Допиши в письмо внуку: целую, бабушка",
             "params": {"fajl": "письмо внуку", "dopisat": "Целую, бабушка."}},
        ],
        "return_parameters": _otvet(najdeno=_VARIANTY),
    },
    {
        "name": "otkryt_sajt",
        "description": "Открыть сайт по адресу (adres) или поиск в Яндексе (poisk). Разрешение программа спросит сама.",
        "parameters": {"type": "object", "properties": {
            "adres": {"type": "string", "description": "Адрес сайта, например gosuslugi.ru"},
            "poisk": {"type": "string", "description": "Что искать в интернете"}},
            "required": []},
        "few_shot_examples": [
            {"request": "Открой Госуслуги", "params": {"adres": "gosuslugi.ru"}},
            {"request": "Найди в интернете рецепт блинов на молоке", "params": {"poisk": "рецепт блинов на молоке"}},
            {"request": "Какая погода будет завтра, покажи", "params": {"poisk": "погода на завтра"}},
        ],
        "return_parameters": _otvet(),
    },
    {
        "name": "vernut_kak_bylo",
        "description": "Вернуть последний изменённый документ таким, каким он был до изменения. Разрешение программа спросит сама.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "few_shot_examples": [
            {"request": "Верни как было", "params": {}},
            {"request": "Ой, я передумала, отмени исправление в письме", "params": {}},
        ],
        "return_parameters": _otvet(),
    },
]

NAZVANIYA_FUNKCIJ = {f["name"] for f in FUNKCII}

# Описание действий — это около 2,5 тысячи токенов на каждый вопрос. Поэтому отправляем его
# GigaChat, только если во фразе есть хоть одно из этих слов (начала слов). Список с запасом:
# лишний раз отправить дешевле, чем не суметь выполнить просьбу.
SLOVA_DEJSTVIJ = (
    "найд", "найти", "ищи", "искать", "где ", "куда", "пропал", "открой", "открыть", "покажи", "показать",
    "прочит", "прочт", "читай", "перескаж", "напиш", "написать", "запиш", "записать", "созда", "сохран",
    "замени", "заменить", "исправ", "поправ", "допиш", "дописать", "добав", "верни", "вернуть", "отмени",
    "документ", "файл", "папк", "письм", "фото", "фотограф", "снимк", "картин", "сайт", "интернет",
    "госуслуг", "рецепт", "список", "заметк", "текст", "ворд", "word", "браузер", "поиск", "загуглить",
)


def nuzhny_dejstviya(tekst: str) -> bool:
    """Похоже ли, что для просьбы понадобится действие на компьютере."""
    tekst = (tekst or "").lower().replace("ё", "е") + " "
    return any(slovo in tekst for slovo in SLOVA_DEJSTVIJ)


def chistoe_nazvanie(nazvanie: str) -> str:
    """Безопасное имя файла: без слэшей, двоеточий и прочих запрещённых знаков."""
    nazvanie = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", nazvanie or "")
    nazvanie = re.sub(r"\s+", " ", nazvanie).strip(" .")
    return nazvanie[:MAKS_NAZVANIE].strip() or "Новый документ"


def _korotko(tekst: str, dlina: int = 100) -> str:
    tekst = " ".join((tekst or "").split())
    return tekst if len(tekst) <= dlina else tekst[:dlina].rsplit(" ", 1)[0] + "…"


class Ruki:
    """Выполняет действия, которые выбрал GigaChat.

    korni — разрешённые папки: {"Документы": путь, ...}
    papka_dokumentov — куда создавать новые документы
    kopii — где хранить копии перед изменением
    sistema — модуль системы (otkryt_fajl, otkryt_sajt)
    """

    funkcii = FUNKCII  # описание действий для GigaChat

    @staticmethod
    def nuzhny(tekst: str) -> bool:
        return nuzhny_dejstviya(tekst)

    def __init__(self, korni: dict, papka_dokumentov: Path, kopii: Kopii, sistema):
        self.korni = {nazvanie: Path(put) for nazvanie, put in korni.items()}
        self.papka_dokumentov = Path(papka_dokumentov)
        self.kopii = kopii
        self.sistema = sistema
        self.poslednie: list[Nahodka] = []  # что нашли в прошлый раз — чтобы понять «открой второй»

    # ---------- поиск нужного файла ----------

    def _varianty(self, nahodki):
        return [{"nazvanie": n.nazvanie, "gde": n.gde, "izmenen": n.izmenen} for n in nahodki]

    def _vybrat(self, fajl: str):
        """Находит один файл по названию или описанию. Возвращает (путь, None) или (None, ответ для GigaChat)."""
        fajl = (fajl or "").strip()
        if not fajl:
            return None, {"status": "ne_najdeno", "soobshenie": "Не сказано, какой файл"}
        # Сначала среди того, что нашли в прошлый раз
        for n in self.poslednie:
            if n.nazvanie.casefold() == fajl.casefold() or n.put.name.casefold() == fajl.casefold():
                return n.put, None
        nahodki = najti(fajl, self.korni)
        if not nahodki:
            return None, {"status": "ne_najdeno", "soobshenie": f"Не нашёл «{fajl}» в разрешённых папках. "
                          "Не говори, что файл удалён или пропал: спроси, как он называется или куда его сохраняли."}
        tochnye = [n for n in nahodki if n.nazvanie.casefold() == fajl.casefold()]
        if len(tochnye) == 1:
            return tochnye[0].put, None
        # Один явно лучше остальных (совпало больше слов) — берём его
        if len(nahodki) == 1 or nahodki[0].ochki > nahodki[1].ochki:
            return nahodki[0].put, None
        self.poslednie = nahodki
        return None, {"status": "neskolko", "soobshenie": "Нашлось несколько, спроси, какой нужен",
                      "najdeno": self._varianty(nahodki)}

    def _proverit(self, put: Path) -> Path:
        return proverit_put(put, self.korni.values())

    # ---------- главное ----------

    def vypolnit(self, imya: str, argumenty: dict, podtverdit=None, skazat=None) -> dict:
        """Выполняет действие. Никогда не падает. podtverdit(вопрос) -> bool, skazat(текст)."""
        podtverdit = podtverdit or (lambda vopros: False)  # без способа спросить — ничего не меняем
        skazat = skazat or (lambda tekst: None)
        argumenty = argumenty if isinstance(argumenty, dict) else {}
        if imya not in NAZVANIYA_FUNKCIJ:
            return {"status": "nelzya", "soobshenie": "Такого действия нет"}
        try:
            otvet = getattr(self, "_" + imya)(argumenty, podtverdit, skazat)
        except ZapreshchennyjPut:
            otvet = {"status": "nelzya", "soobshenie": "Этот файл вне разрешённых папок"}
        except Exception as oshibka:
            zhurnal.error("Действие %s не получилось: %s", imya, type(oshibka).__name__)
            otvet = {"status": "oshibka", "soobshenie": "Не получилось"}
        # В журнал — только название действия и итог, без названий файлов и текста
        zhurnal.info("Действие %s: %s", imya, otvet.get("status"))
        return otvet

    def _otkaz_sekrety(self):
        return {"status": "otkaz", "skazat": FRAZY_RUK["sekrety"]}

    def _otmena(self):
        return {"status": "otmeneno", "skazat": FRAZY_RUK["otmeneno"]}

    # ---------- семь действий ----------

    def _najti_fajl(self, a, podtverdit, skazat):
        opisanie = str(a.get("opisanie", ""))
        if est_sekrety(opisanie):
            return self._otkaz_sekrety()
        nahodki = najti(opisanie, self.korni)
        self.poslednie = nahodki
        if not nahodki:
            return {"status": "ne_najdeno", "soobshenie": "Ничего похожего не нашёл в разрешённых папках. "
                          "Не говори, что файл удалён или пропал: спроси, как он называется или куда его сохраняли."}
        return {"status": "gotovo" if len(nahodki) == 1 else "neskolko", "najdeno": self._varianty(nahodki)}

    def _otkryt_fajl(self, a, podtverdit, skazat):
        put, otvet = self._vybrat(str(a.get("fajl", "")))
        if otvet:
            return otvet
        put = self._proverit(put)
        if not mozhno_otkryt(put):
            return {"status": "nelzya", "soobshenie": "Такие файлы я не открываю: это может быть программа"}
        self.sistema.otkryt_fajl(put)
        return {"status": "gotovo", "soobshenie": f"Открыл «{put.stem if put.is_file() else put.name}»"}

    def _prochitat_dokument(self, a, podtverdit, skazat):
        put, otvet = self._vybrat(str(a.get("fajl", "")))
        if otvet:
            return otvet
        put = self._proverit(put)
        if put.suffix.lower() == STARYJ_WORD:
            return {"status": "nelzya", "soobshenie": "Это файл старого Word. Его можно только открыть. "
                    "Чтобы я мог его читать, родные могут пересохранить его в Word в формате docx."}
        if put.suffix.lower() not in MOZHNO_CHITAT:
            return {"status": "nelzya", "soobshenie": "Я умею читать только документы Word (docx) и простой текст"}
        tekst = skryt_sekrety(dokumenty.prochitat(put)).strip()
        if not tekst:
            return {"status": "gotovo", "soobshenie": "Документ пустой"}
        if a.get("kak") == "pereskazat":
            return {"status": "gotovo", "tekst": tekst[:MAKS_DLYA_PERESKAZA]}
        skazat(tekst[:MAKS_VSLUH])
        # Документ уже прозвучал: отвечаем сами, без лишнего запроса к GigaChat
        celikom = len(tekst) <= MAKS_VSLUH
        return {"status": "gotovo", "zavershit": True,
                "skazat": FRAZY_RUK["prochital"] if celikom else FRAZY_RUK["prochital_nachalo"]}

    def _sozdat_dokument(self, a, podtverdit, skazat):
        nazvanie = chistoe_nazvanie(str(a.get("nazvanie", "")))
        tekst = str(a.get("tekst", ""))
        if est_sekrety(nazvanie + "\n" + tekst):
            return self._otkaz_sekrety()
        rasshirenie = ".txt" if a.get("format") == "txt" else ".docx"
        self.papka_dokumentov.mkdir(parents=True, exist_ok=True)
        put = self.papka_dokumentov / (nazvanie + rasshirenie)
        nomer = 2
        while put.exists():  # чужой файл не перезаписываем никогда
            put = self.papka_dokumentov / f"{nazvanie} ({nomer}){rasshirenie}"
            nomer += 1
        put = self._proverit(put)
        papka = self.papka_dokumentov.name
        if not podtverdit(f"Создать документ «{put.stem}» в папке {papka}?"):
            return self._otmena()
        dokumenty.sozdat(put, tekst)
        return {"status": "gotovo", "soobshenie": f"Создан документ «{put.stem}» в папке {papka}"}

    def _izmenit_dokument(self, a, podtverdit, skazat):
        chto = str(a.get("zamenit_chto") or "")
        na_chto = str(a.get("zamenit_na") or "")
        dopisat = str(a.get("dopisat") or "")
        if not chto and not dopisat:
            return {"status": "nelzya", "soobshenie": "Не сказано, что изменить"}
        if est_sekrety("\n".join([chto, na_chto, dopisat])):
            return self._otkaz_sekrety()
        put, otvet = self._vybrat(str(a.get("fajl", "")))
        if otvet:
            return otvet
        put = self._proverit(put)
        if put.suffix.lower() == STARYJ_WORD:
            return {"status": "nelzya", "soobshenie": "Это файл старого Word. Его можно только открыть. "
                    "Чтобы я мог его менять, родные могут пересохранить его в Word в формате docx."}
        if put.suffix.lower() not in MOZHNO_CHITAT:
            return {"status": "nelzya", "soobshenie": "Я умею менять только документы Word (docx) и простой текст"}
        if chto and not dokumenty.est_li_tekst(put, chto):
            return {"status": "ne_najdeno", "soobshenie": f"В документе нет слов «{chto}»"}
        if chto:
            vopros = f"Заменить в документе «{put.stem}» «{_korotko(chto)}» на «{_korotko(na_chto)}»?"
        else:
            vopros = f"Дописать в документ «{put.stem}»: «{_korotko(dopisat)}»?"
        if not podtverdit(vopros):
            return self._otmena()
        self.kopii.sohranit(put)  # копия ДО изменения
        if chto:
            dokumenty.zamenit(put, chto, na_chto)
        else:
            dokumenty.dobavit(put, dopisat)
        return {"status": "gotovo", "soobshenie": f"Документ «{put.stem}» изменён, копия сохранена"}

    def _otkryt_sajt(self, a, podtverdit, skazat):
        adres = str(a.get("adres") or "").strip()
        poisk = str(a.get("poisk") or "").strip()
        if est_sekrety(adres + "\n" + poisk):
            return self._otkaz_sekrety()
        if adres:
            try:
                polnyj = adres_sajta(adres)
            except PlohojAdres:
                return {"status": "nelzya", "soobshenie": "Странный адрес сайта, такой не открываю"}
            vopros = f"Открыть сайт {adres.removeprefix('https://').removeprefix('http://')}?"
        elif poisk:
            polnyj = adres_poiska(poisk)
            vopros = f"Открыть поиск в Яндексе: {_korotko(poisk)}?"
        else:
            return {"status": "nelzya", "soobshenie": "Не сказано, какой сайт"}
        if not podtverdit(vopros):
            return self._otmena()
        self.sistema.otkryt_sajt(polnyj)
        return {"status": "gotovo", "soobshenie": "Открыл в браузере"}

    def _vernut_kak_bylo(self, a, podtverdit, skazat):
        zapis = self.kopii.poslednyaya()
        if not zapis:
            return {"status": "ne_najdeno", "soobshenie": "Я ещё ничего не менял, возвращать нечего"}
        put = self._proverit(Path(zapis["fajl"]))
        if not podtverdit(f"Вернуть документ «{put.stem}» как было?"):
            return self._otmena()
        self.kopii.vernut()
        return {"status": "gotovo", "soobshenie": f"Документ «{put.stem}» снова такой, как был"}
