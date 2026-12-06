"""Модель распознавания речи: где лежит, как скачать и проверить.

Модель: маленькая русская потоковая модель от авторов Vosk, переделанная для sherpa-onnx.
Лицензия Apache 2.0 (можно использовать в платной программе).
Скачивается один раз (около 24 МБ), дальше программа работает без интернета.
Для продажи модель будет сразу внутри установщика (шаг 6).
"""

import hashlib
import logging
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from pomoshnik.nastrojki import PAPKA_PROEKTA

zhurnal = logging.getLogger(__name__)

IMYA_MODELI = "sherpa-onnx-streaming-zipformer-small-ru-vosk-int8-2025-08-16"
ADRES_MODELI = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    f"{IMYA_MODELI}.tar.bz2"
)
# Контрольная сумма: если файл скачался с ошибкой или подменён, мы это заметим
SHA256_MODELI = "6ba68a01ff3c5445aaf2d61e9b97b026f1149dcc9049d11af3f44f55176341d8"

PAPKA_MODELEJ = PAPKA_PROEKTA / "models"
PAPKA_DANNYH = Path(__file__).resolve().parent / "dannye"

# Файлы, без которых модель не работает
NUZHNYE_FAJLY = ("encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "tokens.txt")


def papka_modeli(papka_modelej: Path = PAPKA_MODELEJ) -> Path:
    return papka_modelej / IMYA_MODELI


def est_li_model(papka_modelej: Path = PAPKA_MODELEJ) -> bool:
    """Проверяет, что модель уже скачана целиком."""
    papka = papka_modeli(papka_modelej)
    return all((papka / f).is_file() for f in NUZHNYE_FAJLY)


def skachat_model(papka_modelej: Path = PAPKA_MODELEJ, progress=None) -> None:
    """Скачивает и распаковывает модель. progress(процент) вызывается по ходу скачивания.

    Если что-то пошло не так (нет интернета, файл испорчен), выбрасывает ошибку,
    а программа покажет понятное сообщение.
    """
    papka_modelej.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=papka_modelej) as vremennaya:
        arhiv = Path(vremennaya) / "model.tar.bz2"
        zhurnal.info("Скачиваю модель распознавания речи")
        with urllib.request.urlopen(ADRES_MODELI, timeout=60) as otvet, open(arhiv, "wb") as f:
            vsego = int(otvet.headers.get("Content-Length") or 0)
            skachano = 0
            while kusok := otvet.read(256 * 1024):
                f.write(kusok)
                skachano += len(kusok)
                if progress and vsego:
                    progress(int(skachano * 100 / vsego))
        summa = hashlib.sha256(arhiv.read_bytes()).hexdigest()
        if summa != SHA256_MODELI:
            raise ValueError("Скачанная модель повреждена (контрольная сумма не совпала)")
        with tarfile.open(arhiv, "r:bz2") as tar:
            # filter="data" не даёт архиву записать файлы за пределы папки
            tar.extractall(papka_modelej, filter="data")
    zhurnal.info("Модель распознавания речи скачана")
