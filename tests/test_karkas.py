"""Автоматические проверки заготовки проекта (шаг 0).

Запуск: python -m pytest
"""

import importlib
import logging
import os
import subprocess
import sys
from pathlib import Path

from pomoshnik.nastrojki import (
    DOPUSTIMYE_PAPKI,
    FAJL_NASTROEK,
    PAPKA_PROEKTA,
    Nastrojki,
    zagruzit_klyuch_gigachat,
    zagruzit_nastrojki,
)
from pomoshnik.zhurnal import nastroit_zhurnal


def test_vse_moduli_zagruzhayutsya():
    """Все части программы на месте и загружаются без ошибок."""
    for imya in (
        "ushi", "golos", "mozg", "ruki", "okno", "nastrojki", "zhurnal",
        "sistema", "sistema.windows", "sistema.macos", "sistema.drugaya",
    ):
        importlib.import_module(f"pomoshnik.{imya}")


def test_nastoyashchij_fajl_nastroek_chitaetsya():
    """Файл настроек из проекта читается, и в нём правильные значения из ТЗ."""
    n = zagruzit_nastrojki(FAJL_NASTROEK)
    assert n.model == "GigaChat-2"
    assert n.maks_dejstvij_na_prosbu == 5
    assert n.pauza_konca_frazy_sek == 2.0
    assert n.zhdat_podtverzhdeniya_sek == 15.0
    assert set(n.razreshennye_papki) == set(DOPUSTIMYE_PAPKI)


def test_net_fajla_nastroek_ne_padaem(tmp_path):
    """Если файла настроек нет, программа берёт значения по умолчанию."""
    assert zagruzit_nastrojki(tmp_path / "net_takogo.toml") == Nastrojki()


def test_isporchennyj_fajl_nastroek_ne_padaem(tmp_path):
    """Если файл настроек испорчен, программа не падает."""
    f = tmp_path / "settings.toml"
    f.write_text("это [[ не настройки = = =", encoding="utf-8")
    assert zagruzit_nastrojki(f) == Nastrojki()


def test_strannye_znacheniya_zamenyayutsya(tmp_path):
    """Неверные или опасные значения заменяются на значения по умолчанию."""
    f = tmp_path / "settings.toml"
    f.write_text(
        '[ruki]\nmaks_dejstvij_na_prosbu = 1000\n'
        'razreshennye_papki = ["documents", "C:/Windows", "../.."]\n'
        '[okno]\nrazmer_shrifta = "огромный"\n',
        encoding="utf-8",
    )
    n = zagruzit_nastrojki(f)
    assert n.maks_dejstvij_na_prosbu == 5
    assert n.razmer_shrifta == 36
    # Системные папки и обходные пути через настройки не пропускаются
    assert n.razreshennye_papki == ["documents"]


def test_klyuch_chitaetsya_iz_otdelnogo_fajla(tmp_path):
    f = tmp_path / "secrets.toml"
    assert zagruzit_klyuch_gigachat(f) is None
    f.write_text('[gigachat]\nklyuch_avtorizacii = " abc123secret "\n', encoding="utf-8")
    assert zagruzit_klyuch_gigachat(f) == "abc123secret"


def test_klyuch_ne_popadaet_v_git():
    """Файл с ключом GigaChat указан в .gitignore, значит, в git не попадёт."""
    if not (PAPKA_PROEKTA / ".git").exists():
        return  # проверка работает только внутри git
    rez = subprocess.run(
        ["git", "check-ignore", "config/secrets.toml"],
        cwd=PAPKA_PROEKTA, capture_output=True, text=True,
    )
    assert rez.returncode == 0, "config/secrets.toml не в .gitignore!"


def test_klyuch_ne_popadaet_v_zhurnal(tmp_path):
    """Даже если ключ случайно окажется в сообщении, в журнал он не попадёт."""
    klyuch = "SUPER-SECRET-KEY-12345"
    fajl = nastroit_zhurnal(sekrety=[klyuch], papka=tmp_path)
    logging.getLogger("test").warning("пробуем записать ключ %s", klyuch)
    # Закрываем файл журнала, иначе Windows не даст его прочитать и удалить
    kornevoj = logging.getLogger()
    for h in list(kornevoj.handlers):
        h.flush()
        kornevoj.removeHandler(h)
        h.close()
    tekst = fajl.read_text(encoding="utf-8")
    assert "пробуем записать ключ" in tekst
    assert klyuch not in tekst


def test_programma_zapuskaetsya():
    """Программа запускается и пишет, что заготовка работает."""
    # На Windows русский текст через «трубу» по умолчанию идёт в другой кодировке,
    # поэтому просим программу писать в UTF-8
    okruzhenie = dict(os.environ, PYTHONIOENCODING="utf-8")
    rez = subprocess.run(
        [sys.executable, "-m", "pomoshnik", "--info"],
        cwd=PAPKA_PROEKTA, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env=okruzhenie,
    )
    assert rez.returncode == 0, rez.stderr
    assert "Заготовка проекта работает" in rez.stdout


def test_sistema_opredelyaetsya():
    """Программа понимает, на какой системе работает, и берёт нужный файл."""
    from pomoshnik import sistema

    imya = sistema.kakaya_sistema()
    assert imya in ("windows", "macos", "drugaya")
    ozhidaemoe = {"windows": "Windows", "macos": "macOS", "drugaya": "неподдерживаемая система"}
    assert sistema.tekushchaya().NAZVANIE == ozhidaemoe[imya]


def test_sistema_vybiraet_pravilnyj_fajl(monkeypatch):
    """Для Windows берётся файл windows.py, для Mac — macos.py."""
    from pomoshnik import sistema

    monkeypatch.setattr(sys, "platform", "win32")
    assert sistema.tekushchaya().NAZVANIE == "Windows"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert sistema.tekushchaya().NAZVANIE == "macOS"
