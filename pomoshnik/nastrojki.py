"""Настройки: читаем файл config/settings.toml и файл с ключом config/secrets.toml.

Главное правило: программа никогда не падает из-за настроек.
Если файла нет, он испорчен или в нём странное значение, берём значение по умолчанию
и пишем об этом в журнал.
"""

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

zhurnal = logging.getLogger(__name__)

# Папка проекта (на уровень выше папки с кодом)
PAPKA_PROEKTA = Path(__file__).resolve().parent.parent
FAJL_NASTROEK = PAPKA_PROEKTA / "config" / "settings.toml"
FAJL_SEKRETOV = PAPKA_PROEKTA / "config" / "secrets.toml"

# Единственные папки, которые вообще можно разрешить помощнику
DOPUSTIMYE_PAPKI = ("documents", "desktop", "downloads", "pictures")


@dataclass
class Nastrojki:
    """Все настройки программы с безопасными значениями по умолчанию."""

    imya: str = "Помощник"
    golos: str = ""
    skorost_rechi: float = 0.9
    pauza_konca_frazy_sek: float = 2.0
    zhdat_podtverzhdeniya_sek: float = 15.0
    razmer_shrifta: int = 36
    model: str = "GigaChat-2"
    soobshenij_v_istorii: int = 6
    maks_dejstvij_na_prosbu: int = 5
    razreshennye_papki: list = field(default_factory=lambda: list(DOPUSTIMYE_PAPKI))
    papka_proverki: str = ""


def _vzyat(razdel: dict, klyuch: str, po_umolchaniyu, tip, minimum=None, maksimum=None):
    """Берёт одно значение из раздела настроек и проверяет его.

    Если значения нет, у него не тот тип или оно вне разумных границ,
    возвращает значение по умолчанию.
    """
    znachenie = razdel.get(klyuch, po_umolchaniyu)
    # Целое число подходит туда, где ждём дробное (например, 2 вместо 2.0)
    if tip is float and isinstance(znachenie, int) and not isinstance(znachenie, bool):
        znachenie = float(znachenie)
    if not isinstance(znachenie, tip) or isinstance(znachenie, bool):
        zhurnal.warning("Настройка %s: неверное значение, беру %r", klyuch, po_umolchaniyu)
        return po_umolchaniyu
    if minimum is not None and znachenie < minimum:
        zhurnal.warning("Настройка %s: слишком маленькое значение, беру %r", klyuch, po_umolchaniyu)
        return po_umolchaniyu
    if maksimum is not None and znachenie > maksimum:
        zhurnal.warning("Настройка %s: слишком большое значение, беру %r", klyuch, po_umolchaniyu)
        return po_umolchaniyu
    return znachenie


def zagruzit_nastrojki(put: Path = FAJL_NASTROEK) -> Nastrojki:
    """Читает файл настроек. При любой проблеме возвращает настройки по умолчанию."""
    n = Nastrojki()
    try:
        with open(put, "rb") as f:
            dannye = tomllib.load(f)
    except FileNotFoundError:
        zhurnal.warning("Файл настроек не найден, беру настройки по умолчанию")
        return n
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError):
        zhurnal.error("Файл настроек испорчен, беру настройки по умолчанию")
        return n

    def razdel(imya):
        r = dannye.get(imya, {})
        return r if isinstance(r, dict) else {}

    n.imya = _vzyat(razdel("pomoshnik"), "imya", n.imya, str).strip() or Nastrojki.imya
    n.golos = _vzyat(razdel("golos"), "nazvanie", n.golos, str)
    n.skorost_rechi = _vzyat(razdel("golos"), "skorost", n.skorost_rechi, float, 0.3, 3.0)
    n.pauza_konca_frazy_sek = _vzyat(razdel("rech"), "pauza_konca_frazy_sek", n.pauza_konca_frazy_sek, float, 0.5, 10.0)
    n.zhdat_podtverzhdeniya_sek = _vzyat(razdel("rech"), "zhdat_podtverzhdeniya_sek", n.zhdat_podtverzhdeniya_sek, float, 3.0, 120.0)
    n.razmer_shrifta = _vzyat(razdel("okno"), "razmer_shrifta", n.razmer_shrifta, int, 12, 200)
    n.model = _vzyat(razdel("mozg"), "model", n.model, str).strip() or Nastrojki.model
    n.soobshenij_v_istorii = _vzyat(razdel("mozg"), "soobshenij_v_istorii", n.soobshenij_v_istorii, int, 0, 50)
    n.maks_dejstvij_na_prosbu = _vzyat(razdel("ruki"), "maks_dejstvij_na_prosbu", n.maks_dejstvij_na_prosbu, int, 1, 20)

    # Разрешённые папки: оставляем только те, что есть в списке допустимых.
    # Так через настройки нельзя открыть помощнику, например, папку Windows.
    papki = razdel("ruki").get("razreshennye_papki", n.razreshennye_papki)
    if isinstance(papki, list):
        horoshie = [p for p in papki if isinstance(p, str) and p in DOPUSTIMYE_PAPKI]
        if len(horoshie) != len(papki):
            zhurnal.warning("В списке разрешённых папок есть недопустимые значения, они пропущены")
        n.razreshennye_papki = list(dict.fromkeys(horoshie))
    else:
        zhurnal.warning("Список разрешённых папок испорчен, беру по умолчанию")

    # Папка для проверки: только простое имя одной папки внутри Документов,
    # без «..», слэшей и прочего, чтобы через неё нельзя было выйти наружу.
    papka = _vzyat(razdel("ruki"), "papka_proverki", n.papka_proverki, str).strip()
    if papka and (len(papka) > 60 or papka.startswith(".") or any(z in papka for z in '/\\:*?"<>|')):
        zhurnal.warning("Папка для проверки названа странно, работаю без неё")
        papka = ""
    n.papka_proverki = papka

    return n


def zagruzit_klyuch_gigachat(put: Path = FAJL_SEKRETOV) -> str | None:
    """Читает ключ GigaChat из отдельного файла. Если ключа нет, возвращает None."""
    try:
        with open(put, "rb") as f:
            dannye = tomllib.load(f)
    except FileNotFoundError:
        zhurnal.info("Файл с ключом GigaChat пока не создан")
        return None
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError):
        zhurnal.error("Файл с ключом GigaChat испорчен")
        return None
    razdel = dannye.get("gigachat", {})
    klyuch = razdel.get("klyuch_avtorizacii", "") if isinstance(razdel, dict) else ""
    if not isinstance(klyuch, str) or not klyuch.strip():
        return None
    return klyuch.strip()
