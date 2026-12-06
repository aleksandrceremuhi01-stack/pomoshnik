"""Проверки мозга (GigaChat) без интернета: вместо GigaChat — поддельное подключение."""

import copy
import logging
import threading
import time

import httpx
import pytest
from gigachat import exceptions as e

from pomoshnik import __main__ as glavnaya
from pomoshnik.mozg import FRAZY, INSTRUKCIYA, Mozg, OshibkaMozga, OtvetModeli, ochistit_dlya_rechi, sozdat_podklyuchenie
from pomoshnik.mozg.gigachat_pryamo import perevesti_oshibku
from pomoshnik.nastrojki import Nastrojki, zagruzit_klyuch_gigachat
from pomoshnik.razgovor import SOOBSHCHENIYA, Razgovor
from pomoshnik.ushi.raspoznavanie import Sobytie


class PoddelnoePodklyuchenie:
    """Притворяется GigaChat: запоминает, что ему прислали, и отвечает заготовкой.

    otvety — очередь ответов по порядку: строка (текст) или OtvetModeli (например, с действием).
    """

    def __init__(self, otvet="Здравствуйте! Чем помочь?", oshibka=None, zaderzhka=0.0, otvety=None):
        self.otvet = otvet
        self.oshibka = oshibka
        self.zaderzhka = zaderzhka
        self.otvety = list(otvety or [])
        self.prislano = []
        self.funkcii = []
        self.odnovremenno = 0
        self.maks_odnovremenno = 0

    def sprosit(self, soobshcheniya, funkcii=None):
        self.odnovremenno += 1
        self.maks_odnovremenno = max(self.maks_odnovremenno, self.odnovremenno)
        try:
            time.sleep(self.zaderzhka)
            self.prislano.append(copy.deepcopy(soobshcheniya))
            self.funkcii.append(funkcii)
            if self.oshibka:
                raise self.oshibka
            otvet = self.otvety.pop(0) if self.otvety else self.otvet
            if isinstance(otvet, str):
                otvet = OtvetModeli(tekst=otvet)
            otvet.tokeny = {"zapros": 50, "otvet": 10, "vsego": 60}
            return otvet
        finally:
            self.odnovremenno -= 1


def oshibka_otveta(klass, kod):
    return klass("https://api.giga.chat/v1/chat/completions", kod, b"", None)


# --- Что уходит в GigaChat ---

def test_instrukciya_s_imenem_i_vopros():
    p = PoddelnoePodklyuchenie()
    otvet = Mozg(p, "Добрыня").otvetit("Какая сегодня погода?")
    assert otvet == "Здравствуйте! Чем помочь?"
    soobshcheniya = p.prislano[0]
    assert soobshcheniya[0]["role"] == "system"
    assert "по имени Добрыня" in soobshcheniya[0]["content"]
    assert soobshcheniya[-1] == {"role": "user", "content": "Какая сегодня погода?"}


def test_instrukciya_kak_v_tz():
    # Ключевые правила из раздела 7 ТЗ на месте
    for kusok in ["на «вы»", "без терминов", "мошенников", "пароли", "только через функции"]:
        assert kusok in INSTRUKCIYA


def test_istoriya_obrezaetsya():
    p = PoddelnoePodklyuchenie()
    mozg = Mozg(p, "Добрыня", soobshenij_v_istorii=4)
    for i in range(5):
        mozg.otvetit(f"вопрос {i}")
    poslednee = p.prislano[-1]
    # инструкция + 4 последних сообщения истории + новый вопрос
    assert len(poslednee) == 1 + 4 + 1
    assert poslednee[1]["content"] == "вопрос 2"
    assert len(mozg.istoriya) == 4


def test_bez_istorii():
    p = PoddelnoePodklyuchenie()
    mozg = Mozg(p, "Добрыня", soobshenij_v_istorii=0)
    mozg.otvetit("раз")
    mozg.otvetit("два")
    assert len(p.prislano[-1]) == 2
    assert mozg.istoriya == []


def test_tolko_odin_zapros_za_raz():
    # Бесплатный режим: строго по одному запросу
    p = PoddelnoePodklyuchenie(zaderzhka=0.05)
    mozg = Mozg(p, "Добрыня")
    potoki = [threading.Thread(target=mozg.otvetit, args=(f"вопрос {i}",)) for i in range(4)]
    for t in potoki:
        t.start()
    for t in potoki:
        t.join()
    assert len(p.prislano) == 4
    assert p.maks_odnovremenno == 1


# --- Ошибки: спокойная фраза, программа не падает ---

def test_bez_klyucha():
    assert Mozg(None, "Добрыня").otvetit("привет") == FRAZY["net_klyucha"]
    assert sozdat_podklyuchenie(Nastrojki(), None) is None
    assert sozdat_podklyuchenie(Nastrojki(), "") is None


@pytest.mark.parametrize(
    "oshibka, vid",
    [
        (httpx.ConnectError("нет сети"), "net_svyazi"),
        (httpx.ReadTimeout("долго"), "net_svyazi"),
        (oshibka_otveta(e.AuthenticationError, 401), "klyuch"),
        (oshibka_otveta(e.ForbiddenError, 403), "klyuch"),
        (oshibka_otveta(e.RateLimitError, 429), "zanyat"),
        (oshibka_otveta(e.ResponseError, 402), "zakonchilos"),
        (oshibka_otveta(e.ServerError, 500), "oshibka"),
        (ValueError("что-то странное"), "oshibka"),
    ],
)
def test_oshibki_perevodyatsya_v_ponyatnye(oshibka, vid):
    assert perevesti_oshibku(oshibka).vid == vid
    p = PoddelnoePodklyuchenie(oshibka=perevesti_oshibku(oshibka))
    assert Mozg(p, "Добрыня").otvetit("привет") == FRAZY[vid]


def test_neozhidannaya_oshibka_ne_ronyaet():
    p = PoddelnoePodklyuchenie(oshibka=RuntimeError("сломалось"))
    assert Mozg(p, "Добрыня").otvetit("привет") == FRAZY["oshibka"]


def test_pustoj_otvet():
    assert Mozg(PoddelnoePodklyuchenie(otvet=""), "Добрыня").otvetit("привет") == FRAZY["pusto"]


def test_v_frazah_net_tehnicheskih_slov():
    for fraza in FRAZY.values():
        for slovo in ["error", "ошибка 4", "token", "API", "http", "Exception"]:
            assert slovo not in fraza


# --- Ответ готов к чтению вслух ---

def test_ochistka_dlya_rechi():
    tekst = "**Конечно!** Вот что можно сделать:\n- позвонить внуку\n1. Открыть сайт https://ya.ru 😊"
    chisto = ochistit_dlya_rechi(tekst)
    assert chisto == "Конечно! Вот что можно сделать: позвонить внуку Открыть сайт"


def test_ochistka_ostavlyaet_russkij_tekst_i_znaki():
    tekst = "Хорошо, Мария Ивановна — сейчас найду «Письмо внуку». Подождите, пожалуйста?"
    assert ochistit_dlya_rechi(tekst) == tekst


# --- Журнал: токены есть, ключа и текста нет ---

def test_tokeny_v_zhurnale_a_teksta_net(caplog):
    caplog.set_level(logging.INFO)
    Mozg(PoddelnoePodklyuchenie(otvet="Секретный ответ"), "Добрыня").otvetit("Мой личный вопрос")
    zapisi = caplog.text
    assert "к оплате 60" in zapisi
    assert "Мой личный вопрос" not in zapisi
    assert "Секретный ответ" not in zapisi


def test_podklyuchenie_ne_pishet_klyuch_v_zhurnal(caplog, tmp_path):
    from pomoshnik.mozg.gigachat_pryamo import PodklyuchenieGigaChat

    caplog.set_level(logging.DEBUG)
    klyuch = "VEVTVC1LRVktTkUtUE9LQVpZVkFUOjEyMzQ1Njc4OTA="
    p = PodklyuchenieGigaChat(klyuch, "GigaChat-2", fajl_sertifikata=tmp_path / "net.crt")
    assert p.klient._settings.verify_ssl_certs is True  # проверку сертификатов не отключили
    assert klyuch not in caplog.text


# --- Разговор с мозгом ---

class Zapis:
    def __init__(self):
        self.sobytiya = []

    def pokazat_sostoyanie(self, t):
        self.sobytiya.append(("sostoyanie", t))

    def pokazat_tekst(self, t):
        self.sobytiya.append(("tekst", t))

    def skazat(self, t):
        self.sobytiya.append(("skazal", t))

    def sbrosit(self):
        pass


def test_razgovor_sprashivaet_mozg_i_govorit_otvet():
    z = Zapis()
    mozg = Mozg(PoddelnoePodklyuchenie(otvet="Сегодня суббота."), "Добрыня")
    r = Razgovor(z, z, z, None, "Добрыня", pauza_posle_rechi=0, mozg=mozg)
    r.obrabotat(Sobytie("fraza", "какой сегодня день"))
    assert z.sobytiya == [
        ("tekst", "Какой сегодня день"),
        ("sostoyanie", SOOBSHCHENIYA["dumayu"]),
        ("tekst", "Сегодня суббота."),
        ("sostoyanie", SOOBSHCHENIYA["otvechayu"]),
        ("skazal", "Сегодня суббота."),
        ("sostoyanie", SOOBSHCHENIYA["zhdu"].format("Добрыня")),
    ]
    assert r.poslednij_otvet == "Сегодня суббота."


def test_razgovor_bez_interneta_govorit_spokojno():
    z = Zapis()
    mozg = Mozg(PoddelnoePodklyuchenie(oshibka=OshibkaMozga("net_svyazi")), "Добрыня")
    r = Razgovor(z, z, z, None, "Добрыня", pauza_posle_rechi=0, mozg=mozg)
    r.obrabotat(Sobytie("fraza", "привет"))
    assert ("skazal", "Нет связи с интернетом. Попробуйте чуть позже.") in z.sobytiya


# --- Команда --klyuch ---

def test_klyuch_sohranyaetsya_v_otdelnyj_fajl(tmp_path):
    fajl = tmp_path / "config" / "secrets.toml"
    klyuch = "MDAwMDAwMDAtMDAwMC0wMDAwOnRlc3Q="
    assert glavnaya.sohranit_klyuch(f"  {klyuch}\n", fajl)
    assert zagruzit_klyuch_gigachat(fajl) == klyuch


@pytest.mark.parametrize("plohoj", ["", "короткий", 'abc"\n[drugoe]\nx = "1234567890123456789', "ключ по-русски длинный-длинный"])
def test_plohoj_klyuch_ne_sohranyaetsya(tmp_path, plohoj):
    fajl = tmp_path / "secrets.toml"
    assert not glavnaya.sohranit_klyuch(plohoj, fajl)
    assert not fajl.exists()


def test_sertifikat_mincifry_na_meste():
    # Без него GigaChat не пустит; проверяем, что лежит именно нужный корневой сертификат
    import base64
    import hashlib

    from pomoshnik.mozg.gigachat_pryamo import FAJL_SERTIFIKATA

    tekst = FAJL_SERTIFIKATA.read_text(encoding="ascii")
    telo = tekst.split("-----BEGIN CERTIFICATE-----")[1].split("-----END CERTIFICATE-----")[0]
    otpechatok = hashlib.sha256(base64.b64decode("".join(telo.split()))).hexdigest().upper()
    assert otpechatok == "D26D2D0231B7C39F92CC738512BA54103519E4405D68B5BD703E9788CA8ECF31"


def test_gigachat_znaet_kakoj_kompyuter():
    p = PoddelnoePodklyuchenie()
    Mozg(p, "Добрыня", kompyuter="компьютер Mac").otvetit("как позвонить внуку")
    assert "У человека компьютер Mac" in p.prislano[0][0]["content"]
    p2 = PoddelnoePodklyuchenie()
    Mozg(p2, "Добрыня").otvetit("привет")
    assert "У человека" not in p2.prislano[0][0]["content"]


def test_u_kazhdoj_sistemy_est_nazvanie_kompyutera():
    from pomoshnik.sistema import drugaya, macos, windows

    assert windows.KOMPYUTER == "компьютер с Windows"
    assert macos.KOMPYUTER == "компьютер Mac"
    assert drugaya.KOMPYUTER == ""
