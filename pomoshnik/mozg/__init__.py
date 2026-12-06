"""Мозг: всё общение с нейросетью GigaChat — только здесь.

Как устроено:
- «Подключение» знает, КУДА и КАК отправить вопрос (сейчас: прямо в GigaChat по ключу).
  Для продажи появится другое подключение (через сервер-посредник или cloud.ru).
  Меняется оно в одном месте: функция sozdat_podklyuchenie() ниже.
- «Мозг» знает, ЧТО отправить: инструкцию для GigaChat, несколько последних сообщений
  разговора и вопрос человека. И что сказать человеку, если что-то пошло не так.

Главное правило: мозг никогда не роняет программу и не показывает технических ошибок.
"""

import logging
import re
import threading

zhurnal = logging.getLogger(__name__)

# Инструкция для GigaChat из ТЗ (раздел 7). {imya} подставляется из настроек.
INSTRUKCIYA = (
    "Ты голосовой помощник по имени {imya} для пожилого человека. Отвечай по-русски, на «вы», "
    "вежливо и тепло. Говори коротко: одно–три простых предложения, без терминов. Твой ответ "
    "прочитают вслух, поэтому не используй списки, смайлики, ссылки и разметку. Если просьба "
    "непонятна, задай один уточняющий вопрос. Ничего не выдумывай: если не знаешь, так и скажи. "
    "Действия на компьютере выполняй только через функции. Если человек хочет научиться сам, "
    "объясняй по одному шагу и жди, пока он сделает. Никогда не проси и не принимай пароли, коды "
    "из СМС, данные карт и паспорта. Если человек говорит, что ему звонят из банка, полиции или "
    "«службы безопасности» и просят деньги, перевод или код, спокойно предупреди, что это похоже "
    "на мошенников, и посоветуй положить трубку и позвонить родным."
)

# Дополнение к инструкции: на каком компьютере человек (решено с пользователем 6.12.2026),
# иначе GigaChat советует наугад, например несуществующее приложение
O_KOMPYUTERE = " У человека {kompyuter}: советы давай именно для него."

# Что сказать человеку при разных бедах — спокойно и без технических слов
FRAZY = {
    "net_klyucha": "Я пока не подключён к GigaChat. Попросите родных добавить ключ.",
    "net_svyazi": "Нет связи с интернетом. Попробуйте чуть позже.",
    "klyuch": "Не получается подключиться к GigaChat. Попросите родных проверить ключ.",
    "zanyat": "Я сейчас немного занят. Попробуйте, пожалуйста, через минуту.",
    "zakonchilos": "Закончился запас бесплатных ответов GigaChat. Попросите родных проверить.",
    "oshibka": "Что-то пошло не так. Попробуйте, пожалуйста, ещё раз чуть позже.",
    "pusto": "Простите, я не нашёл, что ответить. Скажите, пожалуйста, по-другому.",
}


class OshibkaMozga(Exception):
    """Понятная ошибка подключения. vid — ключ из FRAZY."""

    def __init__(self, vid: str):
        super().__init__(vid)
        self.vid = vid


def ochistit_dlya_rechi(tekst: str) -> str:
    """Убирает из ответа то, что нельзя прочитать вслух: разметку, ссылки, смайлики."""
    tekst = re.sub(r"https?://\S+", "", tekst)                      # ссылки
    tekst = re.sub(r"[*_#`>|~]+", "", tekst)                         # разметка
    tekst = re.sub(r"^\s*[-•]\s*", "", tekst, flags=re.MULTILINE)    # маркеры списков
    tekst = re.sub(r"^\s*\d+[.)]\s*", "", tekst, flags=re.MULTILINE)  # нумерация
    # Смайлики и прочие значки (всё за пределами обычных букв, цифр и знаков)
    tekst = "".join(b for b in tekst if ord(b) < 0x2190)
    tekst = re.sub(r"\s+", " ", tekst)
    return tekst.strip()


class Mozg:
    """Задаёт вопросы GigaChat и возвращает ответ, который можно сразу сказать вслух."""

    def __init__(self, podklyuchenie, imya: str, soobshenij_v_istorii: int = 6, kompyuter: str = ""):
        self.podklyuchenie = podklyuchenie  # None, если ключа нет
        self.instrukciya = INSTRUKCIYA.format(imya=imya)
        if kompyuter:
            self.instrukciya += O_KOMPYUTERE.format(kompyuter=kompyuter)
        self.soobshenij_v_istorii = soobshenij_v_istorii
        self.istoriya: list[dict] = []
        # Бесплатный режим разрешает только один запрос за раз: замок не пускает второй
        self.zamok = threading.Lock()

    def otvetit(self, vopros: str) -> str:
        """Возвращает ответ для человека. Никогда не выбрасывает ошибок."""
        if self.podklyuchenie is None:
            return FRAZY["net_klyucha"]
        with self.zamok:
            soobshcheniya = [{"role": "system", "content": self.instrukciya}]
            if self.soobshenij_v_istorii > 0:
                soobshcheniya += self.istoriya[-self.soobshenij_v_istorii:]
            soobshcheniya.append({"role": "user", "content": vopros})
            try:
                otvet, tokeny = self.podklyuchenie.sprosit(soobshcheniya)
            except OshibkaMozga as oshibka:
                zhurnal.warning("GigaChat не ответил: %s", oshibka.vid)
                return FRAZY.get(oshibka.vid, FRAZY["oshibka"])
            except Exception as oshibka:
                zhurnal.error("Неожиданная ошибка мозга: %s", type(oshibka).__name__)
                return FRAZY["oshibka"]

            if tokeny:
                # Пригодится, чтобы посчитать, сколько стоит один пользователь в месяц
                zhurnal.info(
                    "Токены GigaChat: запрос %s, ответ %s, всего %s",
                    tokeny.get("zapros"), tokeny.get("otvet"), tokeny.get("vsego"),
                )
            otvet = ochistit_dlya_rechi(otvet or "")
            if not otvet:
                return FRAZY["pusto"]
            self.istoriya += [
                {"role": "user", "content": vopros},
                {"role": "assistant", "content": otvet},
            ]
            # Храним не больше, чем нужно отправлять
            self.istoriya = self.istoriya[-self.soobshenij_v_istorii:] if self.soobshenij_v_istorii else []
            return otvet


def sozdat_podklyuchenie(nastrojki, klyuch: str | None):
    """ЕДИНСТВЕННОЕ место, где выбирается способ связи с нейросетью.

    Сейчас: прямо в GigaChat по ключу из config/secrets.toml (бесплатный режим, только для разработки).
    Для продажи сюда добавим подключение через свой сервер (шаг 6).
    """
    if not klyuch:
        return None
    from pomoshnik.mozg.gigachat_pryamo import PodklyuchenieGigaChat

    return PodklyuchenieGigaChat(klyuch, nastrojki.model)
