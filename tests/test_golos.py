"""Проверки голоса и разговора (шаг 2, часть «голос»)."""

import pytest

from pomoshnik.sistema import macos, windows


# ---------- Windows: выбор голоса и скорость ----------

GOLOSA_WINDOWS = [
    ("Microsoft David Desktop - English (United States)", "409"),
    ("Microsoft Irina Desktop - Russian", "419"),
    ("Microsoft Pavel - Russian", "419;9"),
]


def test_windows_vybiraet_russkij_golos():
    assert windows.vybrat_golos(GOLOSA_WINDOWS) == 1
    assert windows.vybrat_golos(GOLOSA_WINDOWS, "Pavel") == 2
    assert windows.vybrat_golos(GOLOSA_WINDOWS, "нет такого") == 1


def test_windows_net_russkogo_golosa():
    assert windows.vybrat_golos(GOLOSA_WINDOWS[:1]) is None


@pytest.mark.parametrize("skorost, ozhidanie", [(1.0, 0), (0.9, -1), (0.5, -5), (3.0, 10), (0.0, -10)])
def test_windows_skorost(skorost, ozhidanie):
    assert windows.skorost_v_sapi(skorost) == ozhidanie


# ---------- Mac: список голосов, выбор, команда ----------

SPISOK_MAC = """Alex                en_US    # Most people recognize me by my voice.
Milena              ru_RU    # Здравствуйте! Меня зовут Милена.
Yuri (Enhanced)     ru_RU    # Здравствуйте! Меня зовут Юрий.
Eddy (Russian (Russia)) ru_RU    # Привет! Меня зовут Эдди.
"""


def test_mac_razbor_spiska():
    golosa = macos.razobrat_spisok_golosov(SPISOK_MAC)
    assert ("Milena", "ru_RU") in golosa
    assert ("Yuri (Enhanced)", "ru_RU") in golosa
    assert ("Eddy (Russian (Russia))", "ru_RU") in golosa
    assert ("Alex", "en_US") in golosa


def test_mac_vybor_golosa():
    golosa = macos.razobrat_spisok_golosov(SPISOK_MAC)
    assert macos.vybrat_golos(golosa) == "Milena"
    assert macos.vybrat_golos(golosa, "Yuri (Enhanced)") == "Yuri (Enhanced)"
    assert macos.vybrat_golos([("Alex", "en_US")]) is None


def test_mac_tekst_ne_popadaet_v_komandu(monkeypatch):
    """Текст передаётся отдельно от команды, поэтому не может стать командой."""
    vyzovy = []

    class Rezultat:
        stdout = SPISOK_MAC

    def run(komanda, **kw):
        vyzovy.append((komanda, kw))
        return Rezultat()

    monkeypatch.setattr(macos.subprocess, "run", run)
    g = macos.GolosMac(1.0)
    opasnyj_tekst = "; rm -rf ~ && echo привет"
    g.skazat(opasnyj_tekst)
    komanda, kw = vyzovy[-1]
    assert komanda[0] == macos.PROGRAMMA_SAY
    assert opasnyj_tekst not in " ".join(komanda)
    assert kw["input"] == opasnyj_tekst
    assert "shell" not in kw


def test_mac_skorost_v_granicah():
    assert macos.komanda("Milena", 1.0)[4] == "175"
    assert macos.komanda("Milena", 100)[4] == "400"
    assert macos.komanda("Milena", 0.01)[4] == "80"


# ---------- Общая обёртка голоса ----------

def test_golos_ne_padaet_bez_golosa(monkeypatch):
    from pomoshnik import golos as modul_golosa
    from pomoshnik import sistema
    from pomoshnik.sistema import drugaya

    def slomano(*a, **k):
        raise drugaya.NetRusskogoGolosa()

    # Подменяем систему на заглушку на любой системе (Windows, Mac, облако)
    monkeypatch.setattr(sistema, "tekushchaya", lambda: drugaya)
    monkeypatch.setattr(drugaya, "sozdat_golos", slomano)
    g = modul_golosa.Golos(1.0)
    assert g.est_golos is False
    assert "русский голос" in g.problema
    g.skazat("проверка")  # не падает


def test_golos_ne_padaet_esli_slomalsya_vo_vremya_rechi(monkeypatch):
    from pomoshnik.golos import Golos

    monkeypatch.setenv("POMOSHNIK_BEZ_ZVUKA", "1")
    g = Golos(1.0)

    class Slomannyj:
        def skazat(self, t):
            raise RuntimeError("сломался")

    g.dvizhok = Slomannyj()
    g.skazat("проверка")  # не падает


# ---------- Разговор: уши → экран и голос ----------

class Zapis:
    """Запоминает всё, что с ним делали, по порядку."""

    def __init__(self, zhurnal, imya):
        self.zh, self.imya = zhurnal, imya

    def __getattr__(self, metod):
        return lambda *a: self.zh.append((self.imya, metod, *a))


def sdelat_razgovor():
    from pomoshnik.razgovor import Razgovor

    zh = []
    r = Razgovor(Zapis(zh, "okno"), Zapis(zh, "golos"), Zapis(zh, "ushi"), Zapis(zh, "mikrofon"),
                 "Добрыня", pauza_posle_rechi=0)
    return r, zh


def test_povtoryaet_uslyshannoe():
    from pomoshnik.ushi.raspoznavanie import Sobytie

    r, zh = sdelat_razgovor()
    r.obrabotat(Sobytie("fraza", "найди письмо внуку"))
    assert ("okno", "pokazat_tekst", "Найди письмо внуку") in zh
    assert ("golos", "skazat", "Вы сказали: найди письмо внуку") in zh
    assert r.poslednij_otvet == "Вы сказали: найди письмо внуку"


def test_ne_slushaet_sam_sebya():
    """После своей речи помощник выбрасывает услышанное за это время и начинает слушать заново."""
    from pomoshnik.ushi.raspoznavanie import Sobytie

    r, zh = sdelat_razgovor()
    r.obrabotat(Sobytie("fraza", "привет"))
    poryadok = [(kto, chto) for kto, chto, *_ in zh]
    rech = poryadok.index(("golos", "skazat"))
    assert poryadok.index(("mikrofon", "ochistit")) > rech
    assert poryadok.index(("ushi", "sbrosit")) > rech


def test_ne_rasslyshal_govorit_vsluh():
    from pomoshnik.razgovor import SOOBSHCHENIYA
    from pomoshnik.ushi.raspoznavanie import Sobytie

    r, zh = sdelat_razgovor()
    r.obrabotat(Sobytie("ne_rasslyshal"))
    assert ("golos", "skazat", SOOBSHCHENIYA["ne_rasslyshal"]) in zh
    assert zh[-1] == ("okno", "pokazat_sostoyanie", SOOBSHCHENIYA["zhdu"].format("Добрыня"))


def test_uslyshal_imya_pokazyvaet_slushayu():
    from pomoshnik.razgovor import SOOBSHCHENIYA
    from pomoshnik.ushi.raspoznavanie import Sobytie

    r, zh = sdelat_razgovor()
    r.obrabotat(Sobytie("imya"))
    assert zh == [("okno", "pokazat_sostoyanie", SOOBSHCHENIYA["slushayu"])]


# ---------- Вся цепочка: звук → уши → разговор → голос ----------

def test_vsya_cepochka_na_zvuke(tmp_path):
    from pomoshnik.ushi.model import PAPKA_MODELEJ, est_li_model

    if not est_li_model():
        pytest.skip("модель речи ещё не скачана")
    import test_ushi

    from pomoshnik.razgovor import Razgovor
    from pomoshnik.sistema.drugaya import TihijGolos
    from pomoshnik.ushi.raspoznavanie import Ushi, sozdat_raspoznavatel

    zh = []
    golos = TihijGolos()
    ushi = Ushi(sozdat_raspoznavatel(PAPKA_MODELEJ, "Добрыня", 2.0, tmp_path), "Добрыня")
    r = Razgovor(Zapis(zh, "okno"), golos, ushi, None, "Добрыня", pauza_posle_rechi=0)
    zvuk = test_ushi.prochitat("imya_i_prosba_irina")
    for nachalo in range(0, len(zvuk), 1600):
        for s in ushi.prinyat_zvuk(zvuk[nachalo:nachalo + 1600]):
            r.obrabotat(s)
    assert golos.skazano == ["Вы сказали: найди письмо внуку"]


def test_komanda_skazhi():
    """«python -m pomoshnik --skazhi текст» проверяет голос без микрофона."""
    import os
    import subprocess
    import sys

    from pomoshnik.nastrojki import PAPKA_PROEKTA

    rez = subprocess.run(
        [sys.executable, "-m", "pomoshnik", "--skazhi", "проверка"],
        cwd=PAPKA_PROEKTA, capture_output=True, text=True, encoding="utf-8", timeout=60,
        # Без звука: проверка не должна говорить вслух
        env=dict(os.environ, PYTHONIOENCODING="utf-8", POMOSHNIK_BEZ_ZVUKA="1"),
    )
    assert rez.returncode == 0, rez.stderr
    assert "Говорю голосом: тихий голос для проверок" in rez.stdout


def test_bez_zvuka_nichego_ne_govorit(monkeypatch):
    """В автоматических проверках помощник не говорит вслух."""
    from pomoshnik.golos import Golos

    monkeypatch.setenv("POMOSHNIK_BEZ_ZVUKA", "1")
    g = Golos(1.0)
    g.skazat("тихо")
    assert g.dvizhok.skazano == ["тихо"]
