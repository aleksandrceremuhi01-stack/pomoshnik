"""Проверки «ушей» (шаг 1).

Тестовые фразы в папке tests/zvuki озвучены синтезатором речи, живых голосов там нет.
Проверки с моделью пропускаются, если модель ещё не скачана
(она скачивается при первом запуске программы).
"""

import wave
from pathlib import Path

import numpy as np
import pytest

from pomoshnik.ushi.imya import najti_imya, normalizovat, rasstoyanie
from pomoshnik.ushi.model import PAPKA_MODELEJ, est_li_model

ZVUKI = Path(__file__).parent / "zvuki"
IMYA = "Добрыня"


# ---------- Поиск имени в тексте (без звука) ----------

@pytest.mark.parametrize("tekst, nashli, posle", [
    ("добрыня найди письмо внуку", True, "найди письмо внуку"),
    ("Добрыня, открой сайт госуслуг!", True, "открой сайт госуслуг"),
    ("ой добрыня открой почту", True, "открой почту"),          # имя во втором слове
    ("добрыни найди фото", True, "найди фото"),                 # мелкая ошибка распознавания
    ("добрыня", True, ""),                                      # только имя
    ("ДОБРЫНЯ ПОМОГИ", True, "помоги"),                         # большие буквы
    ("добрый день как ваши дела", False, ""),                   # похожее обычное слово
    ("доброе утро", False, ""),
    ("добрыня никитич победил змея", False, ""),                # мультфильм
    ("вчера мы с соседкой говорили а потом добрыня пришёл", False, ""),  # имя далеко от начала
    ("", False, ""),
])
def test_najti_imya(tekst, nashli, posle):
    assert najti_imya(tekst, IMYA) == (nashli, posle)


def test_korotkoe_imya_bez_oshibok():
    """Для коротких имён ошибки не прощаем, иначе будет срабатывать на похожие слова."""
    assert najti_imya("кузя открой", "Кузя") == (True, "открой")
    assert najti_imya("кузи открой", "Кузя") == (False, "")


def test_vspomogatelnye():
    assert normalizovat("Ёлка, привет!") == ["елка", "привет"]
    assert rasstoyanie("добрыня", "добрыни") == 1
    assert rasstoyanie("добрыня", "добрый") == 2


# ---------- Распознавание настоящего звука ----------

nuzhna_model = pytest.mark.skipif(not est_li_model(), reason="модель речи ещё не скачана")


def prochitat(imya_fajla: str):
    with wave.open(str(ZVUKI / f"{imya_fajla}.wav"), "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        dannye = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return dannye.astype("float32") / 32768


def proslushat(imya_fajla: str, tmp_path, pauza=2.0):
    """Подаёт звук в «уши» кусочками по 0,1 секунды, как с микрофона. Возвращает события."""
    from pomoshnik.ushi.raspoznavanie import Ushi, sozdat_raspoznavatel

    r = sozdat_raspoznavatel(PAPKA_MODELEJ, IMYA, pauza, tmp_path)
    ushi = Ushi(r, IMYA)
    zvuk = prochitat(imya_fajla)
    sobytiya = []
    for nachalo in range(0, len(zvuk), 1600):
        sobytiya += ushi.prinyat_zvuk(zvuk[nachalo:nachalo + 1600])
    return [(s.vid, s.tekst) for s in sobytiya]


@nuzhna_model
def test_imya_i_prosba(tmp_path):
    sobytiya = proslushat("imya_i_prosba_irina", tmp_path)
    assert sobytiya == [("imya", ""), ("fraza", "найди письмо внуку")]


@nuzhna_model
def test_imya_i_prosba_drugoj_golos(tmp_path):
    sobytiya = proslushat("imya_i_prosba_dmitri", tmp_path)
    assert sobytiya[0] == ("imya", "")
    assert sobytiya[-1][0] == "fraza" and "сайт госуслуг" in sobytiya[-1][1]


@nuzhna_model
@pytest.mark.parametrize("fajl", ["televizor", "dobryj_den", "multfilm", "imya_v_seredine_rechi"])
def test_ne_otklikaetsya_bez_obrashcheniya(fajl, tmp_path):
    """Телевизор, обычный разговор и «Добрыня Никитич» — помощник молчит."""
    assert proslushat(fajl, tmp_path) == []


@nuzhna_model
def test_imya_potom_pauza_potom_prosba(tmp_path):
    """Сказали «Добрыня», помолчали, потом сказали просьбу."""
    sobytiya = proslushat("imya_pauza_prosba", tmp_path)
    assert sobytiya == [("imya", ""), ("fraza", "прочитай мне письмо")]


@nuzhna_model
def test_tolko_imya_i_tishina(tmp_path):
    """Сказали только «Добрыня» и замолчали: помощник говорит «не расслышал»."""
    sobytiya = proslushat("tolko_imya", tmp_path)
    assert sobytiya == [("imya", ""), ("ne_rasslyshal", "")]


@nuzhna_model
def test_pauza_iz_nastroek_rabotaet(tmp_path):
    """С короткой паузой (1 секунда) «Добрыня … прочитай» распадается на две фразы,
    но просьба всё равно доходит."""
    sobytiya = proslushat("imya_pauza_prosba", tmp_path, pauza=1.0)
    assert sobytiya[-1] == ("fraza", "прочитай мне письмо")


# ---------- Нет микрофона ----------

def test_net_mikrofona(monkeypatch):
    """Если микрофона нет, программа не падает, а сообщает об этом."""
    from pomoshnik.ushi import mikrofon

    class BezMikrofona:
        def query_devices(self, *a, **k):
            raise ValueError("нет устройства ввода")

        def InputStream(self, *a, **k):
            raise OSError("нет устройства ввода")

    monkeypatch.setattr(mikrofon, "_biblioteka", lambda: BezMikrofona())
    assert mikrofon.est_li_mikrofon() is False
    with pytest.raises(mikrofon.NetMikrofona):
        with mikrofon.Mikrofon(16000):
            pass


def test_net_biblioteki_zvuka(monkeypatch):
    """Даже если звуковая часть системы сломана, программа не падает."""
    from pomoshnik.ushi import mikrofon

    def slomano():
        raise OSError("PortAudio library not found")

    monkeypatch.setattr(mikrofon, "_biblioteka", slomano)
    assert mikrofon.est_li_mikrofon() is False


def test_soobshchenie_net_mikrofona_na_ekrane(monkeypatch):
    """Без микрофона на экране крупно появляется понятная надпись."""
    import pomoshnik.__main__ as glavnaya
    from pomoshnik.nastrojki import Nastrojki
    from pomoshnik.ushi import mikrofon, model

    class Okno:
        def __init__(self):
            self.sostoyaniya = []

        def pokazat_sostoyanie(self, t):
            self.sostoyaniya.append(t)

        def pokazat_tekst(self, t):
            pass

    monkeypatch.setattr(model, "est_li_model", lambda *a: True)
    monkeypatch.setattr(mikrofon, "est_li_mikrofon", lambda: False)
    okno = Okno()
    glavnaya.rabota_ushej(Nastrojki(), okno)
    assert okno.sostoyaniya[-1] == glavnaya.SOOBSHCHENIYA["net_mikrofona"]
