"""Проверки справок: дата и время, погода, курсы, Википедия, город и быстрые ответы без GigaChat.

Настоящий интернет не нужен: вместо сайтов отвечают образцы из tests/dannye.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import unquote_plus

import httpx
import pytest

from pomoshnik.mozg import Mozg, OtvetModeli
from pomoshnik.spravki import FRAZY_SPRAVOK, FUNKCII_SPRAVOK, Spravki, normalizovat, vremya
from pomoshnik.spravki.gorod import Gorod
from pomoshnik.spravki.internet import USER_AGENT, Internet, OshibkaSeti
from pomoshnik.spravki.kursy import Kursy, kody_iz_teksta, razobrat, rubli_slovami
from pomoshnik.spravki.pogoda import Pogoda, opisanie, svodka, temperatura, temperatura_ot_do
from pomoshnik.spravki.vikipediya import Vikipediya, korotkoe_nazvanie, ochistit

DANNYE = Path(__file__).parent / "dannye"
VIKI_BERDSK = json.loads((DANNYE / "vikipediya_berdske.json").read_text(encoding="utf-8"))
CBR = (DANNYE / "cbr_daily.xml").read_bytes()


# ---------------- поддельный интернет ----------------

def utro_segodnya():
    """Сегодня, 10 утра по времени компьютера."""
    return datetime.now().astimezone().replace(hour=10, minute=0, second=0, microsecond=0)


def met_prognoz(nachalo: datetime, kod_zavtra="lightsnow"):
    """Прогноз в формате MET Norway: по часу на 2,5 дня, дальше по 6 часов, всего около 9 дней.
    Сегодня облачно, от -18 утром до -20 к ночи; завтра днём небольшой снег, от -15 до -13."""
    ryad = []
    moment = nachalo.astimezone(timezone.utc)
    konec = moment + timedelta(days=9)
    while moment < konec:
        mestnoe = moment.astimezone(nachalo.tzinfo)
        den = (mestnoe.date() - nachalo.date()).days
        if den == 0:
            temp, kod = -18 - (mestnoe.hour - 10) / 7, "cloudy"
        elif den == 1:
            temp = -15 + (2 if 9 <= mestnoe.hour <= 20 else 0)
            kod = kod_zavtra if 9 <= mestnoe.hour <= 20 else "partlycloudy_night"
        else:
            temp, kod = -10.4, "partlycloudy_day"
        chas = (moment - nachalo).total_seconds() < 60 * 3600
        blok = "next_1_hours" if chas else "next_6_hours"
        ryad.append({"time": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": {
            "instant": {"details": {"air_temperature": round(temp, 1), "wind_speed": 5.2}},
            blok: {"summary": {"symbol_code": kod}, "details": {"precipitation_amount": 0.1 if "snow" in kod else 0}},
        }})
        moment += timedelta(hours=1 if chas else 6)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [83.1, 54.75, 147]},
            "properties": {"meta": {"updated_at": nachalo.isoformat()}, "timeseries": ryad}}


class Sajty:
    """Отвечает вместо настоящих сайтов и запоминает запросы."""

    def __init__(self, pogoda=None, net_svyazi=False):
        self.zaprosy = []
        self.pogoda = pogoda or met_prognoz(utro_segodnya())
        self.net_svyazi = net_svyazi

    def __call__(self, zapros: httpx.Request) -> httpx.Response:
        self.zaprosy.append(zapros)
        if self.net_svyazi:
            raise httpx.ConnectError("нет связи", request=zapros)
        host = zapros.url.host
        if host == "api.met.no":
            if zapros.headers.get("If-Modified-Since"):
                return httpx.Response(304)
            istekaet = datetime.now(timezone.utc) + timedelta(minutes=30)
            return httpx.Response(200, json=self.pogoda, headers={
                "Expires": format_datetime(istekaet, usegmt=True), "Last-Modified": "Sun, 06 Dec 2026 09:18:42 GMT"})
        if host == "ru.wikipedia.org":
            if zapros.url.params.get("prop") == "extracts" and "байкал" in zapros.url.params["gsrsearch"].lower():
                return httpx.Response(200, json={"query": {"pages": [{"title": "Байкал", "index": 1,
                                                                      "extract": "Байка́л — озеро на юге Восточной Сибири."}]}})
            # поиск Википедии не различает большие и маленькие буквы
            if zapros.url.params.get("gsrsearch", "").lower() in ("бердске", "бердск", "москва", "новосибирск", "сочи"):
                return httpx.Response(200, json=VIKI_BERDSK)
            return httpx.Response(200, json={"batchcomplete": True})
        if host == "www.cbr.ru":
            return httpx.Response(200, content=CBR, headers={"Content-Type": "application/xml; charset=windows-1251"})
        return httpx.Response(404)

    def k(self, host):
        return [z for z in self.zaprosy if z.url.host == host]


def internet(sajty):
    return Internet(transport=httpx.MockTransport(sajty))


@pytest.fixture
def spravki(tmp_path):
    sajty = Sajty()
    s = Spravki("Добрыня", tmp_path / "config" / "gorod.json", internet(sajty), poyas=lambda: "Asia/Novosibirsk")
    return s, sajty, tmp_path / "config" / "gorod.json"


# ---------------- дата и время ----------------

@pytest.mark.parametrize("chislo,slovo", [(1, "градус"), (2, "градуса"), (4, "градуса"), (5, "градусов"),
                                          (11, "градусов"), (14, "градусов"), (21, "градус"), (22, "градуса"),
                                          (111, "градусов"), (0, "градусов"), (-3, "градуса")])
def test_okonchaniya(chislo, slovo):
    assert vremya.slovo_po_chislu(chislo, "градус", "градуса", "градусов") == slovo


def test_vremya_slovami():
    assert vremya.skolko_vremeni(datetime(2026, 12, 6, 14, 5)) == "Сейчас 14 часов 5 минут."
    assert vremya.skolko_vremeni(datetime(2026, 12, 6, 21, 1)) == "Сейчас 21 час 1 минута."
    assert vremya.skolko_vremeni(datetime(2026, 12, 6, 3, 0)) == "Сейчас ровно 3 часа."
    assert vremya.kakoe_segodnya(datetime(2026, 12, 6)) == "Сегодня воскресенье, 6 декабря 2026 года."
    assert vremya.dlya_gigachat(datetime(2026, 12, 6, 9, 7)) == "[Сейчас воскресенье, 6 декабря 2026 года, 09:07] "


# ---------------- курсы ЦБ ----------------

def test_kursy_razbor_i_fraza():
    data, valyuty = razobrat(CBR)
    assert data == datetime(2026, 12, 5)
    assert valyuty["USD"] == ("Доллар США", 1, 83.3782)
    assert valyuty["KZT"][1] == 100
    sajty = Sajty()
    kursy = Kursy(internet(sajty))
    assert kursy.skazat(["USD"]) == "Курс Центробанка на 5 декабря: доллар США — 83 рубля 38 копеек."
    assert "тенге, за 100 — 18 рублей 24 копейки" in kursy.skazat(["KZT"])
    vse = kursy.skazat([])  # без валюты — доллар, евро и юань
    assert vse == ("Курс Центробанка на 5 декабря: доллар США — 83 рубля 38 копеек, "
                   "евро — 90 рублей 27 копеек, юань — 12 рублей 44 копейки.")
    assert kursy.skazat(["XXX"]) == "Такой валюты нет в курсах Центробанка."
    assert len(sajty.k("www.cbr.ru")) == 1  # курс скачан один раз, дальше — из памяти


def test_rubli_i_kody():
    assert rubli_slovami(1.01) == "1 рубль 1 копейка"
    assert rubli_slovami(22.0) == "22 рубля"
    assert rubli_slovami(90.2736) == "90 рублей 27 копеек"
    assert kody_iz_teksta("курс доллара и евро") == ["USD", "EUR"]
    assert kody_iz_teksta("почём юань") == ["CNY"]
    assert kody_iz_teksta("сколько стоит сумка") == []


def test_kursy_plohoj_otvet():
    with pytest.raises(OshibkaSeti):
        razobrat(b"<html>oops")


# ---------------- Википедия ----------------

def test_vikipediya_gorod_v_lyubom_padezhe():
    sajty = Sajty()
    viki = Vikipediya(internet(sajty))
    assert viki.najti_gorod("Бердске") == {"gorod": "Бердск", "lat": 54.75, "lon": 83.1}
    zapros = sajty.k("ru.wikipedia.org")[0]
    assert zapros.url.scheme == "https"
    assert zapros.url.params["gsrsearch"] == "Бердске"
    assert "Pomoshnik" in zapros.headers["User-Agent"] and "github.com" in zapros.headers["User-Agent"]
    assert viki.najti_gorod("Абырвалг") is None
    assert viki.najti_gorod("") is None


def test_vikipediya_spravka_bez_udarenij():
    viki = Vikipediya(internet(Sajty()))
    assert viki.spravka("Байкал") == {"nazvanie": "Байкал", "tekst": "Байкал — озеро на юге Восточной Сибири."}
    assert korotkoe_nazvanie("Королёв (город)") == "Королёв"
    assert ochistit("Москва́  —\n столица") == "Москва — столица"


def test_internet_tolko_https_i_oshibki():
    net = Internet(transport=httpx.MockTransport(lambda z: httpx.Response(500)))
    with pytest.raises(OshibkaSeti):
        net.poluchit("http://api.met.no/")
    with pytest.raises(OshibkaSeti):
        net.poluchit("https://api.met.no/")
    with pytest.raises(OshibkaSeti):
        internet(Sajty(net_svyazi=True)).poluchit("https://api.met.no/")
    assert USER_AGENT.startswith("Pomoshnik/")


# ---------------- погода ----------------

@pytest.mark.parametrize("kod,slova", [
    ("clearsky_day", "ясно"), ("fair_night", "малооблачно"), ("partlycloudy_polartwilight", "переменная облачность"),
    ("cloudy", "пасмурно"), ("fog", "туман"), ("lightsnow", "небольшой снег"),
    ("lightsnowshowers_day", "небольшой снег"), ("heavyrain", "сильный дождь"), ("sleet", "мокрый снег"),
    ("rainandthunder", "дождь с грозой"), ("heavyrainshowersandthunder_day", "сильный дождь с грозой"),
    ("neponyatno", ""),
])
def test_opisanie_pogody(kod, slova):
    assert opisanie(kod) == slova


def test_temperatura_slovami():
    assert temperatura(-18.4) == "минус 18 градусов"
    assert temperatura(-0.3) == "ноль градусов"
    assert temperatura(1.2) == "плюс 1 градус"
    assert temperatura(22) == "плюс 22 градуса"
    assert temperatura_ot_do(-15.2, -12.9) == "от минус 15 до минус 13 градусов"
    assert temperatura_ot_do(-15.2, -14.8) == "около минус 15 градусов"


def test_svodka_segodnya_zavtra_i_dalshe():
    seychas = utro_segodnya()
    dannye = met_prognoz(seychas)
    segodnya = svodka(dannye, "Бердск", 0, seychas)
    assert segodnya.startswith("Сейчас в городе Бердск минус 18 градусов, пасмурно.")
    zavtra = svodka(dannye, "Бердск", 1, seychas)
    assert zavtra == "Завтра в городе Бердск от минус 15 до минус 13 градусов, небольшой снег."
    assert svodka(dannye, "Бердск", 2, seychas).startswith("Послезавтра в городе Бердск около минус 10 градусов")
    cherez_5 = svodka(dannye, "Бердск", 5, seychas)
    den = (seychas + timedelta(days=5))
    assert cherez_5.startswith(f"{vremya.V_DEN[den.weekday()].capitalize()}, {den.day} {vremya.MESYACY[den.month - 1]},")
    assert svodka(dannye, "Бердск", 20, seychas).startswith("Прогноз погоды есть только на")


def test_svodka_pozzhe_osadki():
    seychas = utro_segodnya()
    dannye = met_prognoz(seychas)
    for t in dannye["properties"]["timeseries"][3:6]:
        t["data"]["next_1_hours"]["summary"]["symbol_code"] = "lightsnow"
    assert "Позже небольшой снег." in svodka(dannye, "Бердск", 0, seychas)


def test_pogoda_zapas_i_pravila_met():
    sajty = Sajty()
    pogoda = Pogoda(internet(sajty))
    pogoda.prognoz(54.751234, 83.098765)
    pogoda.prognoz(54.75, 83.1)  # тот же город, срок Expires не прошёл — повторно не спрашиваем
    zaprosy = sajty.k("api.met.no")
    assert len(zaprosy) == 1
    assert zaprosy[0].url.params["lat"] == "54.75" and zaprosy[0].url.params["lon"] == "83.10"
    # срок прошёл — спрашиваем с If-Modified-Since, сайт отвечает «не изменилось», берём старый прогноз
    klyuch = next(iter(pogoda._zapas))
    staryj = pogoda._zapas[klyuch]
    pogoda._zapas[klyuch] = (0, staryj[1], staryj[2])
    assert pogoda.prognoz(54.75, 83.1) is staryj[2]
    assert sajty.k("api.met.no")[-1].headers["If-Modified-Since"] == "Sun, 06 Dec 2026 09:18:42 GMT"


# ---------------- город ----------------

def test_gorod_po_chasovomu_poyasu_i_golosom(tmp_path):
    sajty = Sajty()
    fajl = tmp_path / "gorod.json"
    gorod = Gorod(fajl, Vikipediya(internet(sajty)), poyas=lambda: "Asia/Novosibirsk")
    moj = gorod.moj()
    assert moj["sam"] is False and moj["poyas"] == "Asia/Novosibirsk"
    assert sajty.k("ru.wikipedia.org")[0].url.params["gsrsearch"] == "Новосибирск"
    gorod.moj()
    assert len(sajty.k("ru.wikipedia.org")) == 1  # второй раз — из файла
    assert gorod.zapomnit("Бердске")["sam"] is True
    assert json.loads(fajl.read_text(encoding="utf-8"))["gorod"] == "Бердск"
    # человек назвал город сам — смена часового пояса его не сбивает
    gorod2 = Gorod(fajl, Vikipediya(internet(sajty)), poyas=lambda: "Europe/Moscow")
    assert gorod2.moj()["gorod"] == "Бердск"


def test_gorod_neizvesten_i_isporchennyj_fajl(tmp_path):
    fajl = tmp_path / "gorod.json"
    fajl.write_text("{ испорчено", encoding="utf-8")
    gorod = Gorod(fajl, Vikipediya(internet(Sajty())), poyas=lambda: "Etc/UTC")
    assert gorod.moj() is None


def test_gorod_ne_v_git():
    ignor = (Path(__file__).parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "config/gorod.json" in ignor


# ---------------- быстрые ответы без GigaChat ----------------

def test_bystrye_vremya_i_data(spravki):
    s, sajty, _ = spravki
    assert s.bystryj_otvet("Который час?").startswith("Сейчас ")
    assert s.bystryj_otvet("скажи пожалуйста сколько сейчас времени").startswith("Сейчас ")
    assert s.bystryj_otvet("Какое сегодня число?").startswith("Сегодня ")
    assert s.bystryj_otvet("какой сегодня день недели").startswith("Сегодня ")
    assert s.bystryj_otvet("какое число будет завтра") is None
    assert sajty.zaprosy == []  # дата и время — без интернета


def test_bystrye_pogoda(spravki):
    s, sajty, _ = spravki
    podskazka = FRAZY_SPRAVOK["podskazka"].format(imya="Добрыня")
    otvet = s.bystryj_otvet("Какая сегодня погода?")
    assert otvet.startswith("Сейчас в городе Бердск минус")
    assert podskazka in otvet  # город угадан — подсказка, как поправить
    assert podskazka in s.bystryj_otvet("а какая погода завтра")
    assert podskazka not in s.bystryj_otvet("сколько градусов на улице")  # не больше двух раз
    assert "я живу в," not in podskazka  # без недоговорённого «в,»
    assert s.bystryj_otvet("какая погода послезавтра").startswith("Послезавтра")


@pytest.mark.parametrize("vopros", [
    "какая погода через неделю", "какая погода в комнате", "какая погода в Абырвалге", "какая погода была вчера",
    "напиши письмо про погоду", "открой сайт погоды", "курс лечения", "сколько стоит хлеб",
    "расскажи о себе", "расскажи про погоду в мире", "как у тебя дела", "",
])
def test_bystrye_slozhnoe_otdaem_gigachat(spravki, vopros):
    s, _, _ = spravki
    assert s.bystryj_otvet(vopros) is None


def test_bystrye_kurs(spravki):
    s, _, _ = spravki
    assert s.bystryj_otvet("Какой курс доллара?") == "Курс Центробанка на 5 декабря: доллар США — 83 рубля 38 копеек."
    assert "евро" in s.bystryj_otvet("почём евро")
    assert "юань" in s.bystryj_otvet("какой курс валют")


def test_bystrye_pogoda_v_drugom_gorode(spravki):
    s, _, fajl = spravki
    assert s.bystryj_otvet("Какая погода в Сочи?").startswith("Сейчас в городе Бердск")  # образец Википедии — Бердск
    assert s.bystryj_otvet("какая погода будет завтра в городе Сочи").startswith("Завтра в городе")
    assert not fajl.exists() or json.loads(fajl.read_text(encoding="utf-8")).get("gorod") != "Сочи"


def test_bystrye_vikipediya_bez_gigachat(spravki):
    s, _, _ = spravki
    assert s.bystryj_otvet("Расскажи про Байкал") == "В Википедии написано: Байкал — озеро на юге Восточной Сибири."
    assert s.bystryj_otvet("что такое байкал").startswith("В Википедии написано")
    assert s.bystryj_otvet("кто такой Абырвалг Петрович") is None  # не нашлось — решит GigaChat


def test_bystrye_zapomnit_gorod(spravki):
    s, _, fajl = spravki
    assert s.bystryj_otvet("Я живу в Бердске") == "Запомнил: город Бердск. Теперь погоду буду говорить для него."
    assert json.loads(fajl.read_text(encoding="utf-8"))["sam"] is True
    assert FRAZY_SPRAVOK["podskazka"].format(imya="Добрыня") not in s.bystryj_otvet("какая погода")
    assert s.bystryj_otvet("я живу в Абырвалге") == FRAZY_SPRAVOK["ne_nashel_gorod"]


def test_bystrye_bez_interneta(tmp_path):
    s = Spravki("Добрыня", tmp_path / "gorod.json", internet(Sajty(net_svyazi=True)), poyas=lambda: "Europe/Moscow")
    assert s.bystryj_otvet("какая погода") == FRAZY_SPRAVOK["net_svyazi_pogoda"]
    assert s.bystryj_otvet("курс доллара") == FRAZY_SPRAVOK["net_svyazi_kurs"]
    assert s.bystryj_otvet("который час").startswith("Сейчас")  # время работает и без интернета


def test_neizvestnyj_gorod(tmp_path):
    s = Spravki("Добрыня", tmp_path / "gorod.json", internet(Sajty()), poyas=lambda: "Etc/UTC")
    assert s.bystryj_otvet("какая погода") == "Я пока не знаю, в каком вы городе. Скажите, например: Добрыня, я живу в Москве."


def test_normalizovat():
    assert normalizovat("Ну, скажи-ка: КОТОРЫЙ час?!") == "скажи-ка который час"
    assert normalizovat("А какая погода, ёлки?") == "какая погода елки"


def test_gorod_ne_v_zhurnale(spravki, caplog):
    s, _, _ = spravki
    with caplog.at_level(logging.DEBUG):
        s.bystryj_otvet("я живу в Бердске")
        s.bystryj_otvet("какая погода")
        s.vypolnit("spravka_vikipedii", {"zapros": "Байкал"})
    tekst = unquote_plus(caplog.text)  # адреса в журнале могли быть закодированы (%D0%91...)
    assert tekst and "Бердск" not in tekst and "Байкал" not in tekst and "lat=" not in tekst


# ---------------- справки для GigaChat ----------------

def test_opisaniya_funkcij_dlya_gigachat():
    for f in FUNKCII_SPRAVOK:
        assert f["name"].isascii() and f["description"] and f["few_shot_examples"]
        for primer in f["few_shot_examples"]:
            assert set(primer["params"]) <= set(f["parameters"]["properties"])


def test_vypolnit_spravki(spravki):
    s, _, _ = spravki
    pogoda = s.vypolnit("uznat_pogodu", {"cherez_dnej": 1})
    assert pogoda["zavershit"] and pogoda["skazat"].startswith("Завтра в городе Бердск")
    assert s.vypolnit("uznat_pogodu", {"cherez_dnej": "чепуха"})["skazat"].startswith("Сейчас")
    assert s.vypolnit("uznat_pogodu", {"cherez_dnej": 0, "gorod": "Сочи"})["skazat"].startswith("Сейчас в городе")
    assert s.vypolnit("uznat_kurs", {"valyuty": ["eur"]})["skazat"].endswith("евро — 90 рублей 27 копеек.")
    assert s.vypolnit("uznat_kurs", {"valyuty": "USD"})["skazat"].endswith("83 рубля 38 копеек.")
    viki = s.vypolnit("spravka_vikipedii", {"zapros": "Байкал"})
    assert viki["zavershit"] and viki["skazat"] == "В Википедии написано: Байкал — озеро на юге Восточной Сибири."
    assert s.vypolnit("spravka_vikipedii", {"zapros": "Абырвалг"})["skazat"] == FRAZY_SPRAVOK["net_v_vikipedii"]
    assert s.vypolnit("zapomnit_gorod", {"gorod": "Бердск"})["skazat"].startswith("Запомнил")
    assert s.vypolnit("udalit_vse", {})["status"] == "nelzya"
    assert s.vypolnit("uznat_kurs", None)["status"] == "gotovo"


# ---------------- вместе с мозгом ----------------

class Gigachat:
    def __init__(self, *otvety):
        self.otvety = list(otvety)
        self.prislano = []

    def sprosit(self, soobshcheniya, funkcii=None):
        self.prislano.append((list(soobshcheniya), funkcii))
        otvet = self.otvety.pop(0)
        if isinstance(otvet, str):
            otvet = OtvetModeli(tekst=otvet)
        otvet.tokeny = {"zapros": 100, "otvet": 10, "vsego": 110}
        return otvet


def funkciya(imya, **argumenty):
    return OtvetModeli(funkciya={"name": imya, "arguments": argumenty}, functions_state_id="id-1")


def test_mozg_prostoj_vopros_bez_gigachat(spravki):
    s, _, _ = spravki
    g = Gigachat()
    mozg = Mozg(g, "Добрыня", spravki=s)
    assert mozg.otvetit("Который час?").startswith("Сейчас ")
    assert g.prislano == []  # ни одного запроса к GigaChat — ноль токенов
    assert mozg.istoriya[-2]["content"] == "Который час?"  # чтобы GigaChat понял «а завтра?»
    # и без ключа GigaChat простые вопросы работают
    assert Mozg(None, "Добрыня", spravki=s).otvetit("какая погода").startswith("Сейчас в городе")


def test_mozg_pogoda_cherez_gigachat_odin_zapros(spravki):
    s, _, _ = spravki
    g = Gigachat(funkciya("uznat_pogodu", cherez_dnej=1))
    otvet = Mozg(g, "Добрыня", spravki=s).otvetit("Какая погода будет через неделю?")
    assert otvet.startswith("Завтра в городе Бердск")
    assert len(g.prislano) == 1  # фраза готова — второй запрос к GigaChat не нужен
    vopros = g.prislano[0][0][-1]["content"]
    assert vopros.startswith("[Сейчас " + vremya.DNI_NEDELI[datetime.now().weekday()])  # GigaChat знает число
    assert "Сейчас" not in g.prislano[0][0][0]["content"]  # инструкция не меняется — работает кэш GigaChat
    assert {f["name"] for f in g.prislano[0][1]} >= {"uznat_pogodu", "uznat_kurs", "spravka_vikipedii"}


def test_mozg_vikipediya_chitaet_programma(spravki):
    s, _, _ = spravki
    g = Gigachat(funkciya("spravka_vikipedii", zapros="Байкал"))
    otvet = Mozg(g, "Добрыня", spravki=s).otvetit("Мне интересно узнать про самое глубокое озеро Байкал")
    # GigaChat только выбрал справку; читает программа дословно — без искажений и второго запроса
    assert otvet == "В Википедии написано: Байкал — озеро на юге Восточной Сибири."
    assert len(g.prislano) == 1
    assert mozg_istoriya_chistaya(s)


def mozg_istoriya_chistaya(s):
    mozg = Mozg(Gigachat("Хорошо"), "Добрыня", spravki=s)
    mozg.otvetit("как дела")
    return mozg.istoriya[0]["content"] == "как дела"  # в историю — вопрос без пометки о дате


def test_dlya_chteniya():
    from pomoshnik.spravki.vikipediya import dlya_chteniya
    tekst = ("Байкал (бур. Байгал далай) — озеро тектонического происхождения. Самое глубокое озеро. "
             "Юрий Гагарин (9 марта 1934 — 27 марта 1968) — лётчик. Ещё одно длинное предложение, которое " + "и " * 200)
    vsluh = dlya_chteniya(tekst)
    assert vsluh == "Байкал — озеро тектонического происхождения. Самое глубокое озеро. Юрий Гагарин — лётчик."
    assert dlya_chteniya("Первое. Обрезанное на середи...") == "Первое."


def test_mozg_neizvestnaya_funkciya_bez_ruk(spravki):
    s, _, _ = spravki
    g = Gigachat(OtvetModeli(tekst="Не умею.", funkciya={"name": "udalit_fajl", "arguments": {}}))
    assert Mozg(g, "Добрыня", spravki=s).otvetit("Удали всё") == "Не умею."


# ---------------- дни недели, зонт, экономия токенов ----------------

def test_kakoj_den():
    from pomoshnik.spravki import kakoj_den
    # сегодня воскресенье (6): ближайшая суббота — через 6 дней
    assert kakoj_den("какая погода в субботу", segodnya=6) == (6, "какая погода")
    assert kakoj_den("погода во вторник в сочи", segodnya=6) == (2, "погода в сочи")
    assert kakoj_den("какая погода будет в воскресенье", segodnya=6)[0] == 7
    assert kakoj_den("погода в воскресенье", segodnya=6)[0] == 0
    assert kakoj_den("погода послезавтра", segodnya=6)[0] == 2


def test_bystrye_den_nedeli_bez_gigachat(spravki):
    s, _, _ = spravki
    otvet = s.bystryj_otvet("Какая погода будет в субботу?")
    assert otvet and "в городе Бердск" in otvet
    assert "в городе Бердск" in s.bystryj_otvet("Какая погода будет в среду в Сочи")


def test_pro_zont():
    from pomoshnik.spravki.pogoda import pro_zont
    seychas = utro_segodnya()
    assert pro_zont(met_prognoz(seychas), 0, seychas) == "Зонт не понадобится: осадков не ожидается."
    assert pro_zont(met_prognoz(seychas), 1, seychas) == "Дождя не будет, зонт не нужен, но ожидается небольшой снег."
    dozhd = met_prognoz(seychas, kod_zavtra="lightrain")
    assert pro_zont(dozhd, 1, seychas) == "Зонт лучше взять: ожидается небольшой дождь."


def test_bystrye_zont(spravki):
    s, _, _ = spravki
    otvet = s.bystryj_otvet("Нужен ли завтра зонтик?")
    assert otvet.startswith("Дождя не будет, зонт не нужен, но ожидается небольшой снег. Завтра в городе Бердск")
    assert s.vypolnit("uznat_pogodu", {"cherez_dnej": 1, "pro_zont": True})["skazat"].startswith("Дождя не будет")


def test_dlya_chteniya_skobki_i_znachki():
    from pomoshnik.spravki.vikipediya import dlya_chteniya
    assert dlya_chteniya("Суворов (13 [24] ноября 1729 (или 1730), Москва) — полководец.") == "Суворов — полководец."
    assert dlya_chteniya("Площадь 31 722 км². Глубина 1642 м.") == \
        "Площадь 31 722 квадратных километра. Глубина 1642 м."
    assert dlya_chteniya("Это 1 км², 25 км², 2,5 км² и 11 %.") == \
        "Это 1 квадратный километр, 25 квадратных километров, 2,5 квадратных километра и 11 процентов."


def test_funkcii_tolko_kogda_nuzhny():
    """Описания функций стоят ~3 тысячи токенов на вопрос — отправляем только нужные."""
    from pomoshnik.proverka_prosb import PROSBY, TEKST
    from pomoshnik.ruki.dejstviya import NAZVANIYA_FUNKCIJ, nuzhny_dejstviya
    for prosba, ozhidaem in PROSBY:
        if ozhidaem & NAZVANIYA_FUNKCIJ and TEKST not in ozhidaem:
            assert nuzhny_dejstviya(prosba), prosba
        if ozhidaem & Spravki.nazvaniya:
            assert Spravki.nuzhny(prosba), prosba
    for razgovor in ["Как у вас дела?", "Спасибо, Добрыня", "Мне звонят из банка и просят код"]:
        assert not nuzhny_dejstviya(razgovor) and not Spravki.nuzhny(razgovor), razgovor


def test_mozg_razgovor_bez_opisanij_funkcij(spravki):
    from pomoshnik.ruki.dejstviya import Ruki
    s, _, _ = spravki

    class RukiZaglushka:
        funkcii = [{"name": "najti_fajl"}]
        nuzhny = staticmethod(Ruki.nuzhny)

    g = Gigachat("Всё хорошо, спасибо!", "Нашёл.", "Не знаю.")
    mozg = Mozg(g, "Добрыня", ruki=RukiZaglushka(), spravki=s)
    mozg.otvetit("Как у вас дела?")
    assert g.prislano[0][1] is None  # простой разговор — без описаний функций, дёшево
    mozg.otvetit("Где моё письмо внуку?")
    assert [f["name"] for f in g.prislano[1][1]] == ["najti_fajl"]  # только действия, без справок
    mozg.otvetit("а второе?")  # короткое продолжение — смотрим на прошлый вопрос
    assert g.prislano[2][1] is not None


def test_vikipediya_snachala_odno_predlozhenie(spravki):
    s, sajty, _ = spravki
    dlinnyj = {"query": {"pages": [{"title": "Суворов", "index": 1, "extract":
               "Суворов (1729—1800) — русский полководец. Генералиссимус. Кавалер всех орденов. "
               "Автор книги «Наука побеждать». Не проиграл ни одного сражения."}]}}
    staryj = sajty.__call__

    def otvet(zapros):
        if zapros.url.params.get("prop") == "extracts":
            return httpx.Response(200, json=dlinnyj)
        return staryj(zapros)

    s.vikipediya.internet = internet(otvet)
    pervoe = s.bystryj_otvet("Кто такой Суворов?")
    assert pervoe == "В Википедии написано: Суворов — русский полководец. Рассказать подробнее?"
    dalshe = s.bystryj_otvet("Да, расскажи")
    assert dalshe.startswith("Генералиссимус. Кавалер всех орденов.")
    while dalshe.endswith("Рассказать подробнее?"):
        dalshe = s.bystryj_otvet("подробнее")
    assert dalshe.endswith("Не проиграл ни одного сражения.")
    assert s.bystryj_otvet("да") is None  # больше читать нечего — «да» уходит дальше как обычно
    # «подробнее» понимаем только сразу после справки
    s.bystryj_otvet("Кто такой Суворов?")
    s.bystryj_otvet("который час")
    assert s.bystryj_otvet("подробнее") is None


def test_bystrye_vyhodnye(spravki):
    from datetime import date
    s, _, _ = spravki
    otvet = s.bystryj_otvet("Будет ли холодно на выходных?")
    assert otvet and otvet.count("в городе Бердск") == (1 if date.today().weekday() == 6 else 2)
    assert "Послезавтра" not in otvet or date.today().weekday() == 3
    assert s.bystryj_otvet("какая погода на выходных в Сочи") is None
