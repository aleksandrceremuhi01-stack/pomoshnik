"""Поиск имени помощника в распознанном тексте.

Здесь нет звука, только текст, поэтому эту часть легко проверять автоматически.

Правила:
- имя должно стоять среди первых трёх слов фразы. Если «Добрыня» прозвучал
  где-то в середине длинной речи (например, по телевизору), помощник не откликается;
- небольшие ошибки распознавания прощаем: «добрыни», «добрынь» тоже считаются;
- «Добрыня Никитич» — это из мультфильма, на это не откликаемся.
"""

# Сколько первых слов фразы проверять на имя
SLOV_DO_IMENI = 3

# Сочетания, в которых имя звучит, но это не обращение к помощнику
NE_OBRASHCHENIE = {
    "добрыня": ("никитич", "никитича", "никитичу", "никитичем"),
}


def normalizovat(tekst: str) -> list[str]:
    """Превращает текст в список слов: маленькие буквы, «ё» как «е», без знаков препинания."""
    tekst = tekst.lower().replace("ё", "е")
    chistyj = "".join(b if b.isalnum() or b.isspace() else " " for b in tekst)
    return chistyj.split()


def rasstoyanie(a: str, b: str) -> int:
    """Сколько букв нужно заменить, добавить или убрать, чтобы из слова a получилось слово b."""
    if len(a) < len(b):
        a, b = b, a
    predydushchaya = list(range(len(b) + 1))
    for i, bukva_a in enumerate(a, 1):
        tekushchaya = [i]
        for j, bukva_b in enumerate(b, 1):
            tekushchaya.append(min(
                predydushchaya[j] + 1,
                tekushchaya[j - 1] + 1,
                predydushchaya[j - 1] + (bukva_a != bukva_b),
            ))
        predydushchaya = tekushchaya
    return predydushchaya[-1]


def pohozhe_na_imya(slovo: str, imya: str) -> bool:
    """Похоже ли слово на имя. Для длинных имён прощаем одну ошибку, для коротких — нет."""
    if slovo == imya:
        return True
    if len(imya) >= 5:
        return rasstoyanie(slovo, imya) <= 1
    return False


def najti_imya(tekst: str, imya: str) -> tuple[bool, str]:
    """Ищет имя помощника в начале фразы.

    Возвращает (нашли ли имя, текст после имени).
    Пример: ("добрыня найди письмо внуку", "Добрыня") -> (True, "найди письмо внуку").
    """
    slova = normalizovat(tekst)
    imya_norm = " ".join(normalizovat(imya))
    if not imya_norm:
        return False, ""
    for nomer, slovo in enumerate(slova[:SLOV_DO_IMENI]):
        if pohozhe_na_imya(slovo, imya_norm):
            ostatok = slova[nomer + 1:]
            isklyucheniya = NE_OBRASHCHENIE.get(imya_norm, ())
            if ostatok and ostatok[0] in isklyucheniya:
                return False, ""
            return True, " ".join(ostatok)
    return False, ""
