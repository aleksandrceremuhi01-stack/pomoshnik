"""Распознавание речи и ожидание имени помощника.

Как это работает простыми словами:
1. Звук с микрофона кусочками попадает в распознаватель (он работает прямо на компьютере).
2. Распознаватель сам замечает конец фразы: человек замолчал на N секунд (N из настроек).
3. Пока имя не прозвучало, помощник «ждёт» и ничего не делает с услышанным.
4. Как только в начале фразы прозвучало имя, помощник «слушает» и после паузы
   отдаёт текст просьбы.
5. Если человек сказал только имя и замолчал, помощник ждёт продолжения ещё немного.
   Если продолжения нет, сообщает «не расслышал».

Звук нигде не сохраняется и никуда не отправляется.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

from pomoshnik.ushi.imya import najti_imya
from pomoshnik.ushi.model import PAPKA_DANNYH, papka_modeli

zhurnal = logging.getLogger(__name__)

CHASTOTA = 16000  # столько замеров звука в секунду ждёт модель

# Состояния помощника
ZHDU = "жду"
SLUSHAYU = "слушаю"


@dataclass
class Sobytie:
    """Что произошло. vid: "imya" (услышал имя), "fraza" (готова просьба), "ne_rasslyshal"."""

    vid: str
    tekst: str = ""


def sozdat_raspoznavatel(papka_modelej: Path, imya: str, pauza_sek: float, papka_vremennaya: Path):
    """Создаёт распознаватель sherpa-onnx с подсказкой, что имя помощника важно услышать."""
    import sherpa_onnx  # подключаем здесь, чтобы остальная программа работала и без него

    papka = papka_modeli(papka_modelej)
    # Файл-подсказка: модель охотнее распознаёт это слово (имя помощника)
    papka_vremennaya.mkdir(parents=True, exist_ok=True)
    podskazka = papka_vremennaya / "podskazka_imya.txt"
    podskazka.write_text(imya.lower().replace("ё", "е") + "\n", encoding="utf-8")
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(papka / "tokens.txt"),
        encoder=str(papka / "encoder.int8.onnx"),
        decoder=str(papka / "decoder.onnx"),
        joiner=str(papka / "joiner.int8.onnx"),
        model_type="zipformer2",
        num_threads=1,  # один поток: не тормозим слабый компьютер
        sample_rate=CHASTOTA,
        decoding_method="modified_beam_search",
        hotwords_file=str(podskazka),
        hotwords_score=1.5,
        modeling_unit="bpe",
        bpe_vocab=str(PAPKA_DANNYH / "bpe.vocab"),
        enable_endpoint_detection=True,
        # Конец фразы: тишина 2.4 с, если ничего не сказано, и pauza_sek после слов
        rule1_min_trailing_silence=max(2.4, pauza_sek),
        rule2_min_trailing_silence=pauza_sek,
        rule3_min_utterance_length=30.0,
    )


class Ushi:
    """Принимает кусочки звука и сообщает о событиях: услышал имя, готова фраза, не расслышал."""

    def __init__(self, raspoznavatel, imya: str, zhdat_prodolzheniya_sek: float = 8.0):
        self.r = raspoznavatel
        self.imya = imya
        self.zhdat_prodolzheniya_sek = zhdat_prodolzheniya_sek
        self.potok = self.r.create_stream()
        self.sostoyanie = ZHDU
        self.vremya = 0.0  # сколько секунд звука уже обработано
        self.zhdu_prodolzheniya_do = None  # до какого времени ждём продолжения после имени

    def sbrosit(self) -> None:
        """Забывает всё услышанное и снова ждёт имя (например, после того как помощник договорил)."""
        self.potok = self.r.create_stream()
        self.sostoyanie = ZHDU
        self.zhdu_prodolzheniya_do = None

    def zhdat_otveta(self, sek: float) -> None:
        """Слушать ответ БЕЗ имени (например, «да» или «нет» на вопрос помощника).

        Следующая фраза целиком придёт как событие «fraza». Если за sek секунд
        ничего не сказали — событие «ne_rasslyshal».
        """
        self.potok = self.r.create_stream()
        self.sostoyanie = SLUSHAYU
        self.zhdu_prodolzheniya_do = self.vremya + sek

    def prinyat_zvuk(self, kusok) -> list[Sobytie]:
        """Принимает кусочек звука (числа от -1 до 1, 16000 в секунду). Возвращает события."""
        sobytiya: list[Sobytie] = []
        self.potok.accept_waveform(CHASTOTA, kusok)
        self.vremya += len(kusok) / CHASTOTA
        while self.r.is_ready(self.potok):
            self.r.decode_stream(self.potok)

        tekst = self.r.get_result(self.potok)

        # Имя и следующее слово прозвучали, пока человек ещё говорит: сразу показываем «Слушаю».
        # Ждём хотя бы одно слово после имени, чтобы не откликаться на «Добрыня Никитич».
        if self.sostoyanie == ZHDU and tekst:
            nashli, posle = najti_imya(tekst, self.imya)
            if nashli and posle:
                self.sostoyanie = SLUSHAYU
                sobytiya.append(Sobytie("imya"))

        if self.r.is_endpoint(self.potok):
            sobytiya += self._konec_frazy(tekst)
            self.r.reset(self.potok)

        # Сказали только имя и замолчали надолго
        if self.zhdu_prodolzheniya_do is not None and self.vremya > self.zhdu_prodolzheniya_do:
            self.zhdu_prodolzheniya_do = None
            self.sostoyanie = ZHDU
            sobytiya.append(Sobytie("ne_rasslyshal"))
        return sobytiya

    def _konec_frazy(self, tekst: str) -> list[Sobytie]:
        """Человек замолчал. Решаем, что делать с услышанной фразой."""
        tekst = tekst.strip()
        if not tekst:
            return []

        # Ждали продолжения после имени: вся фраза и есть просьба
        if self.zhdu_prodolzheniya_do is not None:
            self.zhdu_prodolzheniya_do = None
            self.sostoyanie = ZHDU
            nashli, posle = najti_imya(tekst, self.imya)
            return [Sobytie("fraza", posle if nashli and posle else tekst)]

        nashli, posle = najti_imya(tekst, self.imya)
        if not nashli:
            # Имени нет: это разговор в комнате или телевизор, не отвечаем.
            # Если уже показали «Слушаю», а имя в итоге не подтвердилось, честно говорим.
            bylo = self.sostoyanie
            self.sostoyanie = ZHDU
            return [Sobytie("ne_rasslyshal")] if bylo == SLUSHAYU else []

        sobytiya = [] if self.sostoyanie == SLUSHAYU else [Sobytie("imya")]
        if posle:
            self.sostoyanie = ZHDU
            sobytiya.append(Sobytie("fraza", posle))
        else:
            # Сказали только «Добрыня» — ждём продолжения
            self.sostoyanie = SLUSHAYU
            self.zhdu_prodolzheniya_do = self.vremya + self.zhdat_prodolzheniya_sek
        return sobytiya
