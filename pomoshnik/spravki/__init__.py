"""Справки: Добрыня сам узнаёт и рассказывает голосом погоду, дату и время, курсы ЦБ
и справки из Википедии. Только бесплатные источники, разрешённые для платной программы
(решение пользователя 6.12.2026).

Простые вопросы («который час», «какая погода», «курс доллара») программа решает сама,
без GigaChat: ноль токенов. Остальное GigaChat вызывает через функции ниже.
"""

import logging
import re
from pathlib import Path

from pomoshnik.spravki import vremya
from pomoshnik.spravki.gorod import Gorod
from pomoshnik.spravki.internet import Internet, OshibkaSeti
from pomoshnik.spravki.kursy import Kursy, kody_iz_teksta
from pomoshnik.spravki.pogoda import Pogoda, pro_zont, svodka
from pomoshnik.spravki.vikipediya import MAKS_VSLUH, Vikipediya, predlozheniya_dlya_chteniya

zhurnal = logging.getLogger(__name__)

FRAZY_SPRAVOK = {
    "net_svyazi_pogoda": "Не получается узнать погоду: нет связи с интернетом. Попробуйте чуть позже.",
    "net_svyazi_kurs": "Не получается узнать курс: нет связи с интернетом. Попробуйте чуть позже.",
    "net_svyazi": "Не получается узнать: нет связи с интернетом. Попробуйте чуть позже.",
    "ne_znayu_goroda": "Я пока не знаю, в каком вы городе. Скажите, например: {imya}, я живу в Москве.",
    "ne_nashel_gorod": "Я не нашёл такой город. Скажите, пожалуйста, ещё раз и помедленнее.",
    "zapomnil": "Запомнил: город {gorod}. Теперь погоду буду говорить для него.",
    "podskazka": " Если вы живёте в другом городе, скажите, например: {imya}, я живу в Москве. "
                 "Только вместо Москвы назовите свой город.",
    "vikipediya": "В Википедии написано: {tekst}",
    "podrobnee": " Рассказать подробнее?",
    "net_v_vikipedii": "В Википедии я про это ничего не нашёл.",
    "oshibka": "Не получилось узнать. Попробуйте, пожалуйста, ещё раз чуть позже.",
}

DNEJ_PROGNOZA = 8  # MET Norway даёт прогноз примерно на 9 дней

# ---------------- Описание справок для GigaChat ----------------
_STATUS = {"type": "string", "description": "gotovo — готово; ne_najdeno — не нашёл; oshibka — нет связи"}

FUNKCII_SPRAVOK = [
    {
        "name": "uznat_pogodu",
        "description": "Узнать погоду на сегодня или на день вперёд (до 8 дней). Ответ скажет программа.",
        "parameters": {"type": "object", "properties": {
            "cherez_dnej": {"type": "integer", "description": "0 — сегодня, 1 — завтра, 2 — послезавтра и т. д."},
            "gorod": {"type": "string", "description": "Только если человек назвал другой город"},
            "pro_zont": {"type": "boolean", "description": "true, если спрашивают про зонт или дождь"}},
            "required": ["cherez_dnej"]},
        "few_shot_examples": [
            {"request": "Брать ли завтра зонтик?", "params": {"cherez_dnej": 1, "pro_zont": True}},
            {"request": "Какая погода в Сочи?", "params": {"cherez_dnej": 0, "gorod": "Сочи"}},
        ],
        "return_parameters": {"type": "object", "properties": {"status": _STATUS}},
    },
    {
        "name": "uznat_kurs",
        "description": "Узнать официальный курс валюты ЦБ России на сегодня. Ответ скажет программа.",
        "parameters": {"type": "object", "properties": {
            "valyuty": {"type": "array", "items": {"type": "string"},
                        "description": "Коды валют: USD, EUR, CNY, GBP, KZT, BYN и т. д."}},
            "required": ["valyuty"]},
        "few_shot_examples": [{"request": "Почём сейчас доллар?", "params": {"valyuty": ["USD"]}}],
        "return_parameters": {"type": "object", "properties": {"status": _STATUS}},
    },
    {
        "name": "spravka_vikipedii",
        "description": "Найти в Википедии справку о человеке, месте, событии или предмете. "
                       "Справку программа прочитает сама.",
        "parameters": {"type": "object", "properties": {
            "zapros": {"type": "string", "description": "Что искать, например «Юрий Гагарин»"}},
            "required": ["zapros"]},
        "few_shot_examples": [
            {"request": "Расскажи, кто такой Гагарин", "params": {"zapros": "Юрий Гагарин"}},
            {"request": "Посмотри в Википедии про озеро Байкал", "params": {"zapros": "Байкал"}},
        ],
        "return_parameters": {"type": "object", "properties": {"status": _STATUS}},
    },
    {
        "name": "zapomnit_gorod",
        "description": "Запомнить город, в котором живёт человек (для погоды).",
        "parameters": {"type": "object", "properties": {
            "gorod": {"type": "string", "description": "Название города"}},
            "required": ["gorod"]},
        "few_shot_examples": [{"request": "Я теперь живу в Туле", "params": {"gorod": "Тула"}}],
        "return_parameters": {"type": "object", "properties": {"status": _STATUS}},
    },
]
NAZVANIYA_SPRAVOK = {f["name"] for f in FUNKCII_SPRAVOK}

# ---------------- Быстрые ответы без GigaChat ----------------
# Если во фразе есть эти слова, это просьба про файлы, а не справка — отдаём GigaChat
PRO_FAJLY = ("напиш", "запиш", "созда", "открой", "открыть", "найди", "документ", "файл", "письм",
             "прочитай", "прочти", "допиш", "исправ", "замени", "верни", "сайт")
LISHNEE_V_NACHALE = re.compile(r"^(?:(?:а|и|ну|скажи|скажите|подскажи|подскажите|пожалуйста|мне|ка|не)\s+)+")

GOROD = re.compile(r"(?:я\s+)?(?:сейчас\s+|теперь\s+)?(?:живу|проживаю|нахожусь)\s+в\s+"
                   r"(?:городе\s+|селе\s+|поселке\s+|деревне\s+|станице\s+)?([а-я-]+(?:\s+[а-я-]+){0,2})"
                   r"|мой\s+город\s+([а-я-]+(?:\s+[а-я-]+){0,2})")
VREMYA = re.compile(r"который\s+(?:сейчас\s+)?час|сколько\s+(?:сейчас\s+)?времени|какое\s+(?:сейчас\s+)?время"
                    r"|сколько\s+время")
DATA = re.compile(r"какое\s+(?:сегодня\s+)?число|какой\s+(?:сегодня\s+)?день\s+недели|какой\s+сегодня\s+день"
                  r"|какая\s+(?:сегодня\s+)?дата|какой\s+(?:сейчас\s+)?месяц|какой\s+(?:сейчас\s+)?год")
POGODA = re.compile(r"погод|сколько\s+(?:сейчас\s+)?градусов|какая\s+(?:сейчас\s+)?температура"
                    r"|(?:на\s+улице|будет|ли)\s+(?:\w+\s+)?(?:холодно|тепло|мороз)")
# С этими словами вопрос о погоде сложнее (выходные, прошлое, совет) — отдаём GigaChat
POGODA_SLOZHNO = re.compile(r"недел|был|вчера|через|одеться|одеть|надеть|утром|вечером|ночью|днем")
VYHODNYE = re.compile(r"\b(?:на|в)\s+выходн\w*|\bвыходные")
# «да», «подробнее», «расскажи ещё» после справки из Википедии — читаем дальше
PODROBNEE = re.compile(r"(?:да|давай|ага|конечно|расскажи|расскажите|подробнее|еще|дальше|продолжай)"
                       r"(?:\s+(?:да|давай|расскажи|расскажите|подробнее|еще|дальше|пожалуйста|конечно))*")
# «в субботу», «во вторник» — день недели считает программа (GigaChat в этом ошибается)
DEN_NEDELI = re.compile(r"\b(?:в|во|на)\s+(понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\b")
NOMER_DNYA = {"понедельник": 0, "вторник": 1, "среду": 2, "четверг": 3, "пятницу": 4, "субботу": 5,
              "воскресенье": 6}
ZONT = re.compile(r"зонт")
# Слова, по которым видно, что могут понадобиться справки (тогда их описание уходит GigaChat)
SLOVA_SPRAVOK = ("погод", "градус", "зонт", "холодн", "тепл", "мороз", "дожд", "снег", "прогноз", "одеть",
                 "одеться", "курс", "валют", "доллар", "евро", "юан", "рубл", "почем", "википед", "расскаж",
                 "кто так", "кто был", "что так", "что значит", "живу", "город", "переехал")
# «погода в Сочи», «какая погода завтра в городе Тула» — город после «в»
POGODA_V_GORODE = re.compile(r"\bв\s+(?:городе\s+)?([а-я-]+(?:\s+[а-я-]+){0,2})")
NE_GOROD = {"доме", "квартире", "комнате", "мире", "россии", "стране", "области", "районе", "среднем",
            "целом", "общем", "основном", "норме", "порядке", "течение"}
SLOVA_DNYA = {"сегодня", "сейчас", "завтра", "послезавтра", "будет", "там", "на", "улице"}
# «расскажи про Байкал», «кто такой Суворов», «что такое радуга» — справка из Википедии
VIKIPEDIYA = re.compile(r"(?:расскажи(?:те)?|прочитай(?:те)?)\s+(?:мне\s+)?(?:коротко\s+|немного\s+)?(?:про|о|об)\s+(.+)"
                        r"|кто\s+(?:такой|такая|такие|был|была)\s+(.+)"
                        r"|что\s+такое\s+(.+)")
NE_VIKIPEDIYA = {"себе", "себя", "тебе", "тебя", "мне", "меня", "нас", "нам", "вас", "вам", "это", "этом",
                 "погоде", "погоду", "погода", "сегодня", "завтра", "новости", "новостях", "компьютер", "компьютере"}
KURS = re.compile(r"курс|сколько\s+стоит|почем|по\s+чем")
KURS_BEZ_VALYUTY = re.compile(r"курсы?\s+валют|какой\s+(?:сейчас\s+|сегодня\s+)?курс$")


def kakoj_den(t: str, segodnya: int | None = None) -> tuple[int, str]:
    """Через сколько дней тот день, о котором спрашивают, и фраза без него.
    «в субботу» (а сегодня воскресенье) → 6. segodnya — номер дня недели сегодня (для проверок)."""
    if segodnya is None:
        from datetime import date
        segodnya = date.today().weekday()
    m = DEN_NEDELI.search(t)
    if m:
        cherez = (NOMER_DNYA[m.group(1)] - segodnya) % 7
        if cherez == 0 and re.search(r"будет|следующ", t):
            cherez = 7  # «какая погода будет в воскресенье», а сегодня воскресенье — следующее
        return cherez, " ".join((t[:m.start()] + " " + t[m.end():]).split())
    return (2 if "послезавтра" in t else 1 if "завтра" in t else 0), t


def normalizovat(tekst: str) -> str:
    tekst = (tekst or "").lower().replace("ё", "е")
    tekst = re.sub(r"[^\w\s-]", " ", tekst)
    tekst = re.sub(r"\s+", " ", tekst).strip()
    return LISHNEE_V_NACHALE.sub("", tekst)


class Spravki:
    """imya — имя помощника (для подсказок); fajl_goroda — где хранить город человека."""

    funkcii = FUNKCII_SPRAVOK
    nazvaniya = NAZVANIYA_SPRAVOK

    @staticmethod
    def nuzhny(tekst: str) -> bool:
        """Похоже ли, что для вопроса понадобятся справки (тогда их описание уходит GigaChat)."""
        tekst = (tekst or "").lower().replace("ё", "е")
        return any(slovo in tekst for slovo in SLOVA_SPRAVOK) or bool(DEN_NEDELI.search(tekst))

    def __init__(self, imya: str, fajl_goroda: Path, internet: Internet | None = None, poyas=None):
        self.imya = imya
        internet = internet or Internet()
        self.vikipediya = Vikipediya(internet)
        self.pogoda = Pogoda(internet)
        self.kursy = Kursy(internet)
        if poyas is None:
            self.gorod = Gorod(fajl_goroda, self.vikipediya)
        else:
            self.gorod = Gorod(fajl_goroda, self.vikipediya, poyas)
        self._dalshe: list[str] = []  # непрочитанные предложения справки — на «расскажи подробнее»

    # ---------- готовые фразы ----------

    def skazat_pogodu(self, cherez_dnej: int = 0, drugoj_gorod: str = "", zont: bool = False) -> str:
        try:
            cherez_dnej = max(0, min(int(cherez_dnej or 0), 30))
        except (TypeError, ValueError):
            cherez_dnej = 0
        try:
            if drugoj_gorod:
                mesto = self.gorod.drugoj(drugoj_gorod)
                if not mesto:
                    return FRAZY_SPRAVOK["ne_nashel_gorod"]
            else:
                mesto = self.gorod.moj()
                if not mesto:
                    return FRAZY_SPRAVOK["ne_znayu_goroda"].format(imya=self.imya)
            dannye = self.pogoda.prognoz(mesto["lat"], mesto["lon"])
            tekst = svodka(dannye, mesto["gorod"], cherez_dnej)
            if zont:
                tekst = pro_zont(dannye, cherez_dnej) + " " + tekst
        except OshibkaSeti:
            return FRAZY_SPRAVOK["net_svyazi_pogoda"]
        if not drugoj_gorod and self.gorod.nado_podskazat():
            tekst += FRAZY_SPRAVOK["podskazka"].format(imya=self.imya)
        zhurnal.info("Справка: погода")
        return tekst

    def skazat_pro_vyhodnye(self) -> str:
        """Погода на ближайшие субботу и воскресенье (если сегодня воскресенье — только сегодня)."""
        from datetime import date

        segodnya = date.today().weekday()
        dni = [(5 - segodnya) % 7, (6 - segodnya) % 7]
        if segodnya == 6:
            dni = [0]
        chasti = [self.skazat_pogodu(cherez) for cherez in dni]
        if "в городе" not in chasti[0]:
            return chasti[0]  # нет связи или неизвестен город — одна спокойная фраза
        return " ".join(chasti)

    def skazat_kurs(self, kody: list[str]) -> str:
        kody = [str(k).upper().strip() for k in (kody or []) if str(k).strip()][:5]
        try:
            tekst = self.kursy.skazat(kody)
        except OshibkaSeti:
            return FRAZY_SPRAVOK["net_svyazi_kurs"]
        zhurnal.info("Справка: курс")
        return tekst

    def zapomnit_gorod(self, nazvanie: str) -> str:
        try:
            mesto = self.gorod.zapomnit(nazvanie)
        except OshibkaSeti:
            return FRAZY_SPRAVOK["net_svyazi"]
        if not mesto:
            return FRAZY_SPRAVOK["ne_nashel_gorod"]
        return FRAZY_SPRAVOK["zapomnil"].format(gorod=mesto["gorod"])

    def skazat_iz_vikipedii(self, zapros: str) -> str | None:
        """Читаем начало статьи почти дословно: GigaChat не пересказывает — не исказит и не потратит токены.
        None — в Википедии ничего не нашлось."""
        najdeno = self.vikipediya.spravka(zapros)
        predlozheniya = predlozheniya_dlya_chteniya(najdeno["tekst"]) if najdeno else []
        zhurnal.info("Справка: Википедия, %s", "нашёл" if predlozheniya else "не нашёл")
        if not predlozheniya:
            return None
        # Сначала только первое предложение: длинную справку вслух слушать тяжело
        self._dalshe = predlozheniya[1:]
        return FRAZY_SPRAVOK["vikipediya"].format(tekst=predlozheniya[0]) + self._eshche()

    def _eshche(self) -> str:
        return FRAZY_SPRAVOK["podrobnee"] if self._dalshe else ""

    def prochitat_dalshe(self) -> str:
        """Ещё два-три предложения справки (до 400 букв)."""
        kusok = []
        while self._dalshe and (not kusok or len(" ".join(kusok + [self._dalshe[0]])) <= MAKS_VSLUH):
            kusok.append(self._dalshe.pop(0))
        return " ".join(kusok) + self._eshche()

    # ---------- быстрые ответы ----------

    def bystryj_otvet(self, vopros: str) -> str | None:
        """Ответ без GigaChat на простой вопрос. None — вопрос не простой, пусть решает GigaChat."""
        t = normalizovat(vopros)
        dalshe, self._dalshe = self._dalshe, []  # «подробнее» понимаем только сразу после справки
        if dalshe and PODROBNEE.fullmatch(t):
            self._dalshe = dalshe
            return self.prochitat_dalshe()
        if not t or len(t.split()) > 10 or any(slovo in t for slovo in PRO_FAJLY):
            return None
        try:
            m = GOROD.fullmatch(t)
            if m:
                return self.zapomnit_gorod(m.group(1) or m.group(2))
            if VREMYA.search(t):
                return vremya.skolko_vremeni()
            if DATA.search(t) and not re.search(r"завтра|вчера|будет|был", t):
                return vremya.kakoe_segodnya()
            if POGODA.search(t) or ZONT.search(t):
                if POGODA_SLOZHNO.search(t):
                    return None
                if VYHODNYE.search(t):
                    if POGODA_V_GORODE.search(VYHODNYE.sub("", t)):
                        return None  # выходные в другом городе — пусть решает GigaChat
                    return self.skazat_pro_vyhodnye()
                cherez, t = kakoj_den(t)
                zont = bool(ZONT.search(t))
                m = POGODA_V_GORODE.search(t)
                if not m:
                    return self.skazat_pogodu(cherez, zont=zont)
                # Погода в другом городе: убираем «завтра», «будет» и т. п. из названия
                slova = [s for s in m.group(1).split() if s not in SLOVA_DNYA]
                if not slova or slova[0] in NE_GOROD:
                    return None
                if not self.gorod.drugoj(" ".join(slova)):
                    return None  # не город — пусть разбирается GigaChat
                return self.skazat_pogodu(cherez, " ".join(slova), zont=zont)
            if KURS.search(t):
                kody = kody_iz_teksta(t)
                if kody or KURS_BEZ_VALYUTY.search(t):
                    return self.skazat_kurs(kody)
            m = VIKIPEDIYA.fullmatch(t)
            if m:
                zapros = next(g for g in m.groups() if g)
                if len(zapros.split()) <= 4 and not set(zapros.split()) & NE_VIKIPEDIYA:
                    return self.skazat_iz_vikipedii(zapros)  # не нашлось — None, решит GigaChat
        except OshibkaSeti:
            return FRAZY_SPRAVOK["net_svyazi"]
        except Exception as oshibka:
            zhurnal.error("Справка не получилась: %s", type(oshibka).__name__)
            return FRAZY_SPRAVOK["oshibka"]
        return None

    # ---------- для GigaChat ----------

    def vypolnit(self, imya: str, argumenty: dict, podtverdit=None, skazat=None) -> dict:
        """Выполняет справку, которую выбрал GigaChat. Никогда не падает."""
        a = argumenty if isinstance(argumenty, dict) else {}
        try:
            if imya == "uznat_pogodu":
                return self._gotovo(self.skazat_pogodu(a.get("cherez_dnej", 0), str(a.get("gorod") or ""),
                                                       zont=a.get("pro_zont") is True))
            if imya == "uznat_kurs":
                valyuty = a.get("valyuty") or []
                return self._gotovo(self.skazat_kurs(valyuty if isinstance(valyuty, list) else [valyuty]))
            if imya == "zapomnit_gorod":
                return self._gotovo(self.zapomnit_gorod(str(a.get("gorod") or "")))
            if imya == "spravka_vikipedii":
                try:
                    tekst = self.skazat_iz_vikipedii(str(a.get("zapros") or ""))
                except OshibkaSeti:
                    return self._gotovo(FRAZY_SPRAVOK["net_svyazi"])
                return self._gotovo(tekst or FRAZY_SPRAVOK["net_v_vikipedii"])
        except Exception as oshibka:
            zhurnal.error("Справка %s не получилась: %s", imya, type(oshibka).__name__)
            return self._gotovo(FRAZY_SPRAVOK["oshibka"])
        return {"status": "nelzya", "soobshenie": "Такой справки нет"}

    @staticmethod
    def _gotovo(tekst: str) -> dict:
        # Фраза уже готова — программа говорит её сама, второй запрос к GigaChat не нужен (экономия)
        return {"status": "gotovo", "zavershit": True, "skazat": tekst}


def sozdat_spravki(imya: str, papka_nastroek: Path) -> Spravki:
    return Spravki(imya, Path(papka_nastroek) / "gorod.json")
