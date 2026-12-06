"""Проверки «рук» и всех правил безопасности из раздела 6 ТЗ.

Всё происходит во временных папках, настоящие файлы не трогаются.
Вместо настоящего открытия файлов и сайтов — заглушка, которая только запоминает.
"""

import ast
import os
import time
from pathlib import Path

import docx
import numpy as np
import pytest

from pomoshnik.mozg import FRAZY, Mozg, OtvetModeli
from pomoshnik.nastrojki import zagruzit_nastrojki
from pomoshnik.ruki import razreshennye_papki
from pomoshnik.ruki import bezopasnost as b
from pomoshnik.ruki import dokumenty
from pomoshnik.ruki.dejstviya import FRAZY_RUK, FUNKCII, Ruki, chistoe_nazvanie
from pomoshnik.ruki.kopii import Kopii
from pomoshnik.ruki.poisk import kogda, najti, osnovy
from pomoshnik.sistema import drugaya

PAPKA_RUK = Path(__file__).resolve().parent.parent / "pomoshnik" / "ruki"


# ---------------- Подготовка: временный «компьютер» ----------------

def sdelat_docx(put: Path, tekst: str):
    d = docx.Document()
    for abzac in tekst.split("\n"):
        d.add_paragraph(abzac)
    d.save(str(put))


@pytest.fixture
def komp(tmp_path):
    """Временные папки: Документы (разрешена), Секреты (НЕ разрешена), копии."""
    doki = tmp_path / "Документы"
    doki.mkdir()
    (doki / "Письма").mkdir()
    sdelat_docx(doki / "Письма" / "Письмо внуку Саше.docx", "Дорогой Саша!\nМолоко купила.\nЖду в гости.")
    (doki / "Рецепт пирога.txt").write_text("Мука, яйца, капуста.\nПечь 40 минут.", encoding="utf-8")
    (doki / "старый.doc").write_bytes(b"\xd0\xcf\x11\xe0 old word")
    (doki / "программа.exe").write_bytes(b"MZ")
    (doki / ".скрытое письмо.txt").write_text("тайна", encoding="utf-8")
    chuzhoe = tmp_path / "Секреты"
    chuzhoe.mkdir()
    (chuzhoe / "письмо из банка.txt").write_text("секрет", encoding="utf-8")
    drugaya.otkryto.clear()
    ruki = Ruki({"Документы": doki}, doki, Kopii(tmp_path / "копии"), drugaya)
    return ruki, doki, chuzhoe, tmp_path


class Sprosil:
    """Запоминает вопросы «да/нет» и отвечает заданным ответом."""

    def __init__(self, otvet: bool):
        self.otvet = otvet
        self.voprosy = []

    def __call__(self, vopros):
        self.voprosy.append(vopros)
        return self.otvet


# ---------------- Только разрешённые папки ----------------

def test_put_vnutri_razreshennoj_papki(komp):
    ruki, doki, chuzhoe, _ = komp
    assert b.proverit_put(doki / "Рецепт пирога.txt", [doki]) == (doki / "Рецепт пирога.txt").resolve()


@pytest.mark.parametrize("plohoj", [
    "../Секреты/письмо из банка.txt",
    "Письма/../../Секреты/письмо из банка.txt",
])
def test_obhodnye_puti_s_tochkami(komp, plohoj):
    ruki, doki, chuzhoe, _ = komp
    with pytest.raises(b.ZapreshchennyjPut):
        b.proverit_put(doki / plohoj, [doki])


def test_chuzhaya_papka_i_nepolnyj_put(komp):
    ruki, doki, chuzhoe, _ = komp
    for put in [chuzhoe / "письмо из банка.txt", Path("Рецепт пирога.txt"), Path("/etc/passwd")]:
        with pytest.raises(b.ZapreshchennyjPut):
            b.proverit_put(put, [doki])


def test_ssylka_naruzhu_ne_prohodit(komp):
    ruki, doki, chuzhoe, _ = komp
    os.symlink(chuzhoe, doki / "ярлык")
    os.symlink(chuzhoe / "письмо из банка.txt", doki / "ссылка.txt")
    for put in [doki / "ярлык" / "письмо из банка.txt", doki / "ссылка.txt"]:
        with pytest.raises(b.ZapreshchennyjPut):
            b.proverit_put(put, [doki])
    # и через действия тоже
    assert ruki.vypolnit("otkryt_fajl", {"fajl": "ссылка"})["status"] in ("nelzya", "ne_najdeno")
    assert drugaya.otkryto == []


def test_skrytye_fajly_ne_trogaem(komp):
    ruki, doki, *_ = komp
    with pytest.raises(b.ZapreshchennyjPut):
        b.proverit_put(doki / ".скрытое письмо.txt", [doki])
    assert all(".скрытое" not in v["nazvanie"] for v in ruki.vypolnit("najti_fajl", {"opisanie": "письмо"}).get("najdeno", []))


def test_chuzhaya_papka_ne_vidna_poisku(komp):
    ruki, doki, chuzhoe, _ = komp
    nashlos = ruki.vypolnit("najti_fajl", {"opisanie": "письмо из банка"})
    assert all("банка" not in v["nazvanie"] for v in nashlos.get("najdeno", []))


def test_papka_proverki_iz_nastroek(tmp_path):
    f = tmp_path / "s.toml"
    f.write_text('[ruki]\npapka_proverki = "Проверка Добрыни"\n', encoding="utf-8")
    n = zagruzit_nastrojki(f)
    assert n.papka_proverki == "Проверка Добрыни"

    class Sistema:
        @staticmethod
        def papki_polzovatelya():
            return {"documents": tmp_path / "Documents", "desktop": tmp_path / "Desktop",
                    "downloads": tmp_path / "Downloads", "pictures": tmp_path / "Pictures"}

    korni, papka = razreshennye_papki(n, Sistema)
    assert korni == {"Проверка Добрыни": tmp_path / "Documents" / "Проверка Добрыни"}
    assert papka.is_dir()


@pytest.mark.parametrize("plohaya", ["../Система", "a/b", "..", ".скрытая", "C:\\\\Windows"])
def test_papka_proverki_ne_vyvodit_naruzhu(tmp_path, plohaya):
    f = tmp_path / "s.toml"
    f.write_text(f'[ruki]\npapka_proverki = "{plohaya}"\n', encoding="utf-8")
    assert zagruzit_nastrojki(f).papka_proverki == ""


def test_v_obychnom_rezhime_tolko_chetyre_papki(tmp_path):
    n = zagruzit_nastrojki(tmp_path / "нет.toml")

    class Sistema:
        @staticmethod
        def papki_polzovatelya():
            return {k: tmp_path / k for k in ("documents", "desktop", "downloads", "pictures")}

    korni, papka = razreshennye_papki(n, Sistema)
    assert set(korni) == {"Документы", "Рабочий стол", "Загрузки", "Изображения"}


# ---------------- Никаких удалений, перемещений и команд ----------------

def test_rovno_sem_dejstvij_i_nikakih_udalenij():
    assert {f["name"] for f in FUNKCII} == {
        "najti_fajl", "otkryt_fajl", "prochitat_dokument", "sozdat_dokument",
        "izmenit_dokument", "otkryt_sajt", "vernut_kak_bylo"}
    for f in FUNKCII:
        assert f["name"].replace("_", "").isascii() and f["name"].replace("_", "").isalpha()
        assert f["few_shot_examples"], "к каждому действию — примеры живых фраз"


def test_v_kode_ruk_net_opasnyh_vyzovov():
    """В папке «руки» нет ни одного вызова удаления, перемещения, переименования и запуска команд."""
    zapreshcheno = {"remove", "unlink", "rmtree", "rmdir", "rename", "replace", "move", "system",
                    "popen", "run", "call", "check_call", "check_output", "Popen", "startfile", "exec", "eval"}
    for fajl in PAPKA_RUK.glob("*.py"):
        derevo = ast.parse(fajl.read_text(encoding="utf-8"))
        for uzel in ast.walk(derevo):
            if isinstance(uzel, ast.Call) and isinstance(uzel.func, ast.Attribute):
                imya = uzel.func.attr
                if imya == "replace":
                    # Замена слов в тексте (str.replace) разрешена; os.replace (перезапись файла) — нет
                    assert not (isinstance(uzel.func.value, ast.Name) and uzel.func.value.id in ("os", "shutil")), fajl.name
                    continue
                assert imya not in zapreshcheno, f"{fajl.name}: {imya}"
            if isinstance(uzel, ast.Import) or isinstance(uzel, ast.ImportFrom):
                imena = [a.name for a in uzel.names] + [getattr(uzel, "module", "") or ""]
                assert "subprocess" not in imena and "shutil.rmtree" not in imena, fajl.name


def test_neizvestnoe_dejstvie(komp):
    ruki, *_ = komp
    assert ruki.vypolnit("udalit_fajl", {"fajl": "Рецепт пирога"})["status"] == "nelzya"
    assert ruki.vypolnit("vypolnit_komandu", {"komanda": "rm -rf /"})["status"] == "nelzya"


@pytest.mark.parametrize("imya", ["программа.exe", "x.bat", "x.cmd", "x.ps1", "x.sh", "x.command",
                                  "x.lnk", "x.msi", "x.vbs", "x.js", "x.scr", "x.app", "x.py", "x.jar"])
def test_programmy_ne_otkryvayutsya(imya):
    assert not b.mozhno_otkryt(Path("/tmp/net") / imya)


def test_exe_ne_otkryvaetsya_cherez_dejstvie(komp):
    ruki, *_ = komp
    otvet = ruki.vypolnit("otkryt_fajl", {"fajl": "программа"})
    assert otvet["status"] in ("nelzya", "ne_najdeno")
    assert drugaya.otkryto == []


# ---------------- Пароли, коды, карты ----------------

@pytest.mark.parametrize("tekst", ["мой пароль от почты 12345", "код из смс 4321", "карта 4276 1234 5678 9012",
                                   "4276123456789012", "паспорт 4510 123456", "пин-код 1234", "CVV 123"])
def test_sekrety_nahodyatsya(tekst):
    assert b.est_sekrety(tekst)


@pytest.mark.parametrize("tekst", ["купить хлеб и молоко", "позвонить внуку в 18:30", "телефон 8 913 123 45 67"])
def test_obychnyj_tekst_ne_sekret(tekst):
    assert not b.est_sekrety(tekst)


def test_sekrety_ne_zapisyvayutsya(komp):
    ruki, doki, *_ = komp
    sprosil = Sprosil(True)
    for imya, a in [
        ("sozdat_dokument", {"nazvanie": "Пароли", "tekst": "пароль от госуслуг qwerty"}),
        ("sozdat_dokument", {"nazvanie": "Карта", "tekst": "4276 1234 5678 9012"}),
        ("izmenit_dokument", {"fajl": "Рецепт пирога", "dopisat": "код из смс 1234"}),
        ("otkryt_sajt", {"poisk": "проверить карту 4276123456789012"}),
        ("najti_fajl", {"opisanie": "где мой пароль"}),
    ]:
        otvet = ruki.vypolnit(imya, a, sprosil)
        assert otvet == {"status": "otkaz", "skazat": FRAZY_RUK["sekrety"]}
    assert sprosil.voprosy == []  # даже не спрашивал
    assert not list(doki.glob("Пароли*")) and not list(doki.glob("Карта*"))
    assert drugaya.otkryto == []


def test_sekrety_ne_chitayutsya_vsluh(komp):
    ruki, doki, *_ = komp
    (doki / "Заметки.txt").write_text("Купить хлеб.\nПароль от почты: qwerty\nКарта 4276 1234 5678 9012", encoding="utf-8")
    skazano = []
    ruki.vypolnit("prochitat_dokument", {"fajl": "Заметки", "kak": "vsluh"}, skazat=skazano.append)
    assert "qwerty" not in skazano[0] and "9012" not in skazano[0] and "Купить хлеб" in skazano[0]
    otvet = ruki.vypolnit("prochitat_dokument", {"fajl": "Заметки", "kak": "pereskazat"})
    assert "qwerty" not in otvet["tekst"] and "9012" not in otvet["tekst"]


# ---------------- Подтверждение ----------------

def test_sozdat_tolko_posle_da(komp):
    ruki, doki, *_ = komp
    net = Sprosil(False)
    otvet = ruki.vypolnit("sozdat_dokument", {"nazvanie": "Список покупок", "tekst": "Хлеб\nМолоко"}, net)
    assert otvet == {"status": "otmeneno", "skazat": "Хорошо, ничего не делаю."}
    assert net.voprosy == ["Создать документ «Список покупок» в папке Документы?"]
    assert not (doki / "Список покупок.docx").exists()

    da = Sprosil(True)
    assert ruki.vypolnit("sozdat_dokument", {"nazvanie": "Список покупок", "tekst": "Хлеб\nМолоко"}, da)["status"] == "gotovo"
    assert dokumenty.prochitat(doki / "Список покупок.docx") == "Хлеб\nМолоко"


def test_bez_sposoba_sprosit_nichego_ne_delaet(komp):
    ruki, doki, *_ = komp
    assert ruki.vypolnit("sozdat_dokument", {"nazvanie": "Тест", "tekst": "x"})["status"] == "otmeneno"
    assert ruki.vypolnit("otkryt_sajt", {"adres": "ya.ru"})["status"] == "otmeneno"
    assert not (doki / "Тест.docx").exists() and drugaya.otkryto == []


def test_sozdat_txt_i_ne_perezapisyvat(komp):
    ruki, doki, *_ = komp
    da = Sprosil(True)
    ruki.vypolnit("sozdat_dokument", {"nazvanie": "Рецепт пирога", "tekst": "новый", "format": "txt"}, da)
    assert (doki / "Рецепт пирога.txt").read_text(encoding="utf-8").startswith("Мука")  # старый цел
    assert (doki / "Рецепт пирога (2).txt").read_text(encoding="utf-8") == "новый"


@pytest.mark.parametrize("plohoe, horoshee", [
    ("../../etc/passwd", "etc passwd"), ("Письмо: маме?", "Письмо маме"), ("   ", "Новый документ"), ("..", "Новый документ")])
def test_nazvanie_bez_obhodnyh_putej(plohoe, horoshee):
    assert chistoe_nazvanie(plohoe) == horoshee


def test_sozdaetsya_tolko_v_dokumentah(komp):
    ruki, doki, chuzhoe, tmp = komp
    ruki.vypolnit("sozdat_dokument", {"nazvanie": "../Секреты/взлом", "tekst": "x"}, Sprosil(True))
    assert not (chuzhoe / "взлом.docx").exists()
    assert len(list(doki.glob("*взлом*.docx"))) == 1


def test_sajt_tolko_posle_da(komp):
    ruki, *_ = komp
    assert ruki.vypolnit("otkryt_sajt", {"adres": "gosuslugi.ru"}, Sprosil(False))["status"] == "otmeneno"
    assert drugaya.otkryto == []
    sprosil = Sprosil(True)
    assert ruki.vypolnit("otkryt_sajt", {"adres": "gosuslugi.ru"}, sprosil)["status"] == "gotovo"
    assert sprosil.voprosy == ["Открыть сайт gosuslugi.ru?"]
    assert drugaya.otkryto == ["https://gosuslugi.ru"]
    ruki.vypolnit("otkryt_sajt", {"poisk": "рецепт блинов"}, Sprosil(True))
    assert drugaya.otkryto[-1] == "https://yandex.ru/search/?text=%D1%80%D0%B5%D1%86%D0%B5%D0%BF%D1%82+%D0%B1%D0%BB%D0%B8%D0%BD%D0%BE%D0%B2"


@pytest.mark.parametrize("adres", ["javascript:alert(1)", "file:///etc/passwd", "ftp://x.ru", "localhost", "127.0.0.1",
                                   "http://user:pass@bank.ru", "ya.ru:8080", "", "два слова.ru", "data:text/html,x"])
def test_plohie_adresa(komp, adres):
    ruki, *_ = komp
    with pytest.raises(b.PlohojAdres):
        b.adres_sajta(adres)
    assert ruki.vypolnit("otkryt_sajt", {"adres": adres}, Sprosil(True))["status"] in ("nelzya",)
    assert drugaya.otkryto == []


@pytest.mark.parametrize("otvet, da", [
    ("да", True), ("Да, конечно", True), ("ага давай", True), ("хорошо", True), ("да да", True),
    ("нет", False), ("да нет", False), ("нет, не надо", False), ("не надо", False), ("", False),
    ("а что это", False), ("подожди", False), ("отмена", False)])
def test_ponyat_otvet(otvet, da):
    assert b.ponyat_otvet(otvet) is da


# ---------------- Копии и «верни как было» ----------------

def test_izmenit_s_kopiej_i_vernut(komp):
    ruki, doki, _, tmp = komp
    pis = doki / "Письма" / "Письмо внуку Саше.docx"
    otvet = ruki.vypolnit("izmenit_dokument", {"fajl": "письмо внуку", "zamenit_chto": "молоко", "zamenit_na": "кефир"}, Sprosil(True))
    assert otvet["status"] == "gotovo"
    assert "Кефир купила." in dokumenty.prochitat(pis)  # заглавная буква сохранилась
    assert len(list((tmp / "копии").rglob("*.docx"))) == 1

    sprosil = Sprosil(True)
    assert ruki.vypolnit("vernut_kak_bylo", {}, sprosil)["status"] == "gotovo"
    assert sprosil.voprosy == ["Вернуть документ «Письмо внуку Саше» как было?"]
    assert "Молоко купила." in dokumenty.prochitat(pis)
    # возвращать больше нечего
    assert ruki.vypolnit("vernut_kak_bylo", {}, Sprosil(True))["status"] == "ne_najdeno"


def test_bez_da_ne_menyaet_i_ne_kopiruet(komp):
    ruki, doki, _, tmp = komp
    otvet = ruki.vypolnit("izmenit_dokument", {"fajl": "Рецепт пирога", "dopisat": "Подавать горячим."}, Sprosil(False))
    assert otvet["status"] == "otmeneno"
    assert "горячим" not in (doki / "Рецепт пирога.txt").read_text(encoding="utf-8")
    assert not (tmp / "копии").exists()


def test_dopisat_v_konec(komp):
    ruki, doki, *_ = komp
    ruki.vypolnit("izmenit_dokument", {"fajl": "Рецепт пирога", "dopisat": "Подавать горячим."}, Sprosil(True))
    assert (doki / "Рецепт пирога.txt").read_text(encoding="utf-8").endswith("Печь 40 минут.\nПодавать горячим.\n")


def test_net_takih_slov_ne_sprashivaet(komp):
    ruki, *_ = komp
    sprosil = Sprosil(True)
    otvet = ruki.vypolnit("izmenit_dokument", {"fajl": "Рецепт пирога", "zamenit_chto": "ананас", "zamenit_na": "x"}, sprosil)
    assert otvet["status"] == "ne_najdeno" and sprosil.voprosy == []


def test_vernut_ne_vyhodit_iz_razreshennyh_papok(komp):
    ruki, doki, chuzhoe, tmp = komp
    # Кто-то подменил список копий: файл вне разрешённых папок
    kopii = Kopii(tmp / "копии")
    kopii.sohranit(chuzhoe / "письмо из банка.txt")
    otvet = ruki.vypolnit("vernut_kak_bylo", {}, Sprosil(True))
    assert otvet["status"] == "nelzya"


# ---------------- Старый Word (.doc) ----------------

def test_staryj_word_tolko_otkryt(komp):
    ruki, *_ = komp
    assert ruki.vypolnit("otkryt_fajl", {"fajl": "старый"})["status"] == "gotovo"
    assert drugaya.otkryto[-1].endswith("старый.doc")
    assert ruki.vypolnit("prochitat_dokument", {"fajl": "старый", "kak": "vsluh"})["status"] == "nelzya"
    assert ruki.vypolnit("izmenit_dokument", {"fajl": "старый", "dopisat": "x"}, Sprosil(True))["status"] == "nelzya"


# ---------------- Поиск, открытие, чтение ----------------

def test_najti_po_nazvaniyu_i_tekstu(komp):
    ruki, doki, *_ = komp
    otvet = ruki.vypolnit("najti_fajl", {"opisanie": "письмо внуку"})
    assert otvet["najdeno"][0]["nazvanie"] == "Письмо внуку Саше"
    assert otvet["najdeno"][0]["gde"] == "в папке Письма, это внутри папки Документы"
    assert otvet["najdeno"][0]["izmenen"] == "сегодня"
    # по тексту внутри: «капуста» есть только внутри рецепта
    assert ruki.vypolnit("najti_fajl", {"opisanie": "капуста"})["najdeno"][0]["nazvanie"] == "Рецепт пирога"
    assert ruki.vypolnit("najti_fajl", {"opisanie": "зонтик"})["status"] == "ne_najdeno"


def test_ne_bolshe_treh_variantov_i_vybor(komp):
    ruki, doki, *_ = komp
    for i in range(5):
        (doki / f"Письмо {i}.txt").write_text("x", encoding="utf-8")
    otvet = ruki.vypolnit("otkryt_fajl", {"fajl": "письмо"})
    assert otvet["status"] == "neskolko" and len(otvet["najdeno"]) == 3
    vybrannoe = otvet["najdeno"][1]["nazvanie"]
    assert ruki.vypolnit("otkryt_fajl", {"fajl": vybrannoe})["status"] == "gotovo"
    assert Path(drugaya.otkryto[-1]).stem == vybrannoe


def test_otkryt_papku(komp):
    ruki, doki, *_ = komp
    assert ruki.vypolnit("otkryt_fajl", {"fajl": "Письма"})["status"] == "gotovo"
    assert drugaya.otkryto[-1] == str((doki / "Письма").resolve())


def test_prochitat_vsluh_i_pereskazat(komp):
    ruki, *_ = komp
    skazano = []
    otvet = ruki.vypolnit("prochitat_dokument", {"fajl": "письмо внуку", "kak": "vsluh"}, skazat=skazano.append)
    assert otvet == {"status": "gotovo", "zavershit": True, "skazat": "Это всё."}  # текст не уходит в GigaChat
    assert skazano == ["Дорогой Саша!\nМолоко купила.\nЖду в гости."]
    otvet = ruki.vypolnit("prochitat_dokument", {"fajl": "письмо внуку", "kak": "pereskazat"})
    assert otvet["tekst"].startswith("Дорогой Саша!")


def test_staryj_tekst_v_kodirovke_windows(komp):
    ruki, doki, *_ = komp
    (doki / "Старая заметка.txt").write_bytes("Привет из Windows XP".encode("cp1251"))
    otvet = ruki.vypolnit("prochitat_dokument", {"fajl": "Старая заметка", "kak": "pereskazat"})
    assert otvet["tekst"] == "Привет из Windows XP"


def test_kogda_prostymi_slovami():
    import datetime as dt
    segodnya = dt.date(2026, 12, 6)
    t = lambda d: time.mktime(d.timetuple()) + 3600
    assert kogda(t(segodnya), segodnya) == "сегодня"
    assert kogda(t(dt.date(2026, 12, 5)), segodnya) == "вчера"
    assert kogda(t(dt.date(2026, 3, 8)), segodnya) == "8 марта"
    assert kogda(t(dt.date(2024, 5, 9)), segodnya) == "9 мая 2024 года"


def test_osnovy_slov():
    assert osnovy("где моё письмо внуку") == ["пись", "внук"]


# ---------------- Мозг + руки: как в Cline ----------------

class Gigachat:
    """Поддельный GigaChat: отвечает по очереди заготовками."""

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


def dejstvie(imya, **argumenty):
    return OtvetModeli(funkciya={"name": imya, "arguments": argumenty}, functions_state_id="id-1")


def test_mozg_vyzyvaet_dejstvie_i_otdaet_rezultat(komp):
    ruki, *_ = komp
    g = Gigachat(dejstvie("najti_fajl", opisanie="письмо внуку"), "Нашёл письмо внуку Саше, оно в папке Письма.")
    otvet = Mozg(g, "Добрыня", ruki=ruki).otvetit("Где моё письмо внуку?")
    assert otvet == "Нашёл письмо внуку Саше, оно в папке Письма."
    assert g.prislano[0][1] == FUNKCII  # действия отправляются GigaChat
    vtoroj = g.prislano[1][0]
    assert vtoroj[-2]["function_call"] == {"name": "najti_fajl", "arguments": {"opisanie": "письмо внуку"}}
    assert vtoroj[-2]["functions_state_id"] == "id-1"
    assert vtoroj[-1]["role"] == "function" and "Письмо внуку Саше" in vtoroj[-1]["content"]


def test_mozg_ne_bolshe_pyati_dejstvij(komp):
    ruki, *_ = komp
    g = Gigachat(*[dejstvie("najti_fajl", opisanie="письмо") for _ in range(10)])
    otvet = Mozg(g, "Добрыня", ruki=ruki, maks_dejstvij=5).otvetit("ищи бесконечно")
    assert otvet == FRAZY["mnogo_dejstvij"].format(5)
    assert len(g.prislano) == 6


def test_mozg_net_znachit_nichego(komp):
    ruki, doki, *_ = komp
    g = Gigachat(dejstvie("sozdat_dokument", nazvanie="Покупки", tekst="Хлеб"))
    otvet = Mozg(g, "Добрыня", ruki=ruki).otvetit("запиши хлеб", podtverdit=Sprosil(False))
    assert otvet == "Хорошо, ничего не делаю."
    assert len(g.prislano) == 1 and not list(doki.glob("Покупки*"))


def test_mozg_otkaz_pro_paroli_govorit_programma(komp):
    ruki, *_ = komp
    g = Gigachat(dejstvie("sozdat_dokument", nazvanie="Пароли", tekst="пароль 123"))
    assert Mozg(g, "Добрыня", ruki=ruki).otvetit("запиши пароль", podtverdit=Sprosil(True)) == FRAZY_RUK["sekrety"]


def test_mozg_bez_ruk_ne_otpravlyaet_dejstviya():
    g = Gigachat("Привет!")
    Mozg(g, "Добрыня").otvetit("привет")
    assert g.prislano[0][1] is None


# ---------------- Разговор: «да/нет» голосом ----------------

class Okno:
    def __init__(self):
        self.zapisi = []

    def pokazat_sostoyanie(self, t):
        self.zapisi.append(("sostoyanie", t))

    def pokazat_tekst(self, t):
        self.zapisi.append(("tekst", t))


class Golos:
    def __init__(self):
        self.skazano = []

    def skazat(self, t):
        self.skazano.append(t)


class Mikrofon:
    def __init__(self, kuskov=1000):
        self.kuskov = kuskov

    def sleduyushchij(self):
        if self.kuskov <= 0:
            return None
        self.kuskov -= 1
        return np.zeros(1600, dtype=np.float32)

    def ochistit(self):
        pass


class Ushi:
    """Поддельные уши: после нескольких кусочков звука «слышат» заданную фразу."""

    def __init__(self, fraza):
        self.fraza = fraza
        self.schet = 0
        self.zhdali = None

    def zhdat_otveta(self, sek):
        self.zhdali = sek

    def sbrosit(self):
        pass

    def prinyat_zvuk(self, kusok):
        from pomoshnik.ushi.raspoznavanie import Sobytie

        self.schet += 1
        if self.schet == 5:
            return [Sobytie("fraza", self.fraza)] if self.fraza else [Sobytie("ne_rasslyshal")]
        return []


@pytest.mark.parametrize("fraza, da", [("да", True), ("да конечно", True), ("нет не надо", False), (None, False), ("что", False)])
def test_sprosit_da_net_golosom(fraza, da):
    from pomoshnik.razgovor import Razgovor

    okno, golos, ushi = Okno(), Golos(), Ushi(fraza)
    r = Razgovor(okno, golos, ushi, Mikrofon(), "Добрыня", pauza_posle_rechi=0, zhdat_podtverzhdeniya_sek=15)
    assert r.sprosit_da_net("Создать документ «Покупки»?") is da
    assert golos.skazano == ["Создать документ «Покупки»? Скажите да или нет."]
    assert ushi.zhdali == 15
    assert ("sostoyanie", "Скажите «да» или «нет»") in okno.zapisi


def test_bez_mikrofona_otvet_net():
    from pomoshnik.razgovor import Razgovor

    r = Razgovor(Okno(), Golos(), Ushi("да"), None, "Добрыня", pauza_posle_rechi=0)
    assert r.sprosit_da_net("Открыть сайт?") is False


# ---------------- Настоящие уши слышат «да» и «нет» без имени ----------------

nuzhna_model = pytest.mark.skipif(
    not __import__("pomoshnik.ushi.model", fromlist=["x"]).est_li_model(), reason="модель речи ещё не скачана")


@nuzhna_model
@pytest.mark.parametrize("fajl, ozhidaem", [
    ("otvet_da_irina", True), ("otvet_da_da", True), ("otvet_da_konechno", True), ("otvet_net", False)])
def test_nastoyashchie_ushi_slyshat_otvet(tmp_path, fajl, ozhidaem):
    from test_ushi import prochitat

    from pomoshnik.ushi.model import PAPKA_MODELEJ
    from pomoshnik.ushi.raspoznavanie import Ushi as NastoyashchieUshi
    from pomoshnik.ushi.raspoznavanie import sozdat_raspoznavatel

    ushi = NastoyashchieUshi(sozdat_raspoznavatel(PAPKA_MODELEJ, "Добрыня", 2.0, tmp_path), "Добрыня")
    ushi.zhdat_otveta(15)
    zvuk = np.concatenate([prochitat(fajl), np.zeros(16000 * 16, np.float32)])
    sobytiya = []
    for nachalo in range(0, len(zvuk), 1600):
        sobytiya += ushi.prinyat_zvuk(zvuk[nachalo:nachalo + 1600])
    frazy = [s.tekst for s in sobytiya if s.vid == "fraza"]
    assert len(frazy) == 1 and b.ponyat_otvet(frazy[0]) is ozhidaem


@nuzhna_model
def test_tishina_pri_voprose_eto_net(tmp_path):
    from pomoshnik.ushi.model import PAPKA_MODELEJ
    from pomoshnik.ushi.raspoznavanie import Ushi as NastoyashchieUshi
    from pomoshnik.ushi.raspoznavanie import sozdat_raspoznavatel

    ushi = NastoyashchieUshi(sozdat_raspoznavatel(PAPKA_MODELEJ, "Добрыня", 2.0, tmp_path), "Добрыня")
    ushi.zhdat_otveta(15)
    sobytiya = []
    for _ in range(160):  # 16 секунд тишины
        sobytiya += ushi.prinyat_zvuk(np.zeros(1600, np.float32))
    assert [s.vid for s in sobytiya] == ["ne_rasslyshal"]


def test_proverka_prosb_schitaet_verno():
    from pomoshnik.proverka_prosb import FUNKCII as VSE_FUNKCII
    from pomoshnik.proverka_prosb import PROSBY, proverit

    assert len(PROSBY) == 25
    otvety = [dejstvie("najti_fajl", opisanie="письмо")] + ["Хорошо"] * 24
    g = Gigachat(*otvety)
    vyvod = []
    verno, vsego = proverit(g, "Добрыня", pechat=vyvod.append)
    assert vsego == 25 and verno == 1 + 5  # первая верна + 5 просьб, где верен ответ словами
    assert all(f is VSE_FUNKCII for _, f in g.prislano)
    assert VSE_FUNKCII[:len(FUNKCII)] == FUNKCII


def test_posle_chteniya_vsluh_gigachat_ne_nuzhen(komp):
    ruki, *_ = komp
    g = Gigachat(dejstvie("prochitat_dokument", fajl="рецепт пирога", kak="vsluh"))
    skazano = []
    otvet = Mozg(g, "Добрыня", ruki=ruki).otvetit("прочитай рецепт", skazat=skazano.append)
    assert otvet == "Это всё." and len(g.prislano) == 1
    assert skazano[0].startswith("Мука")


def test_gigachat_znaet_chto_udalyat_nelzya(komp):
    ruki, *_ = komp
    g = Gigachat("Удалять я не умею.")
    Mozg(g, "Добрыня", ruki=ruki).otvetit("удали фото")
    assert "Удалять, перемещать и переименовывать файлы ты не умеешь" in g.prislano[0][0][0]["content"]
