"""Чтение, создание и изменение документов .txt и .docx.

Для .docx используем библиотеку python-docx (лицензия MIT).
Ничего не удаляем: только читаем, создаём новые файлы и меняем текст (после копии и «да»).
"""

import re
from pathlib import Path


class NeNajdenTekst(Exception):
    """В документе нет текста, который просили заменить."""


def _chitat_txt(put: Path) -> str:
    # Старые файлы Windows часто в кодировке cp1251, новые — в utf-8
    dannye = put.read_bytes()
    for kodirovka in ("utf-8-sig", "cp1251"):
        try:
            return dannye.decode(kodirovka)
        except UnicodeDecodeError:
            continue
    return dannye.decode("utf-8", errors="replace")


def _abzacy_docx(dokument):
    """Все абзацы документа, включая абзацы в таблицах."""
    yield from dokument.paragraphs
    for tablica in dokument.tables:
        for stroka in tablica.rows:
            for yachejka in stroka.cells:
                yield from yachejka.paragraphs


def prochitat(put: Path) -> str:
    """Текст документа .txt или .docx."""
    if put.suffix.lower() == ".txt":
        return _chitat_txt(put)
    import docx

    dokument = docx.Document(str(put))
    return "\n".join(a.text for a in _abzacy_docx(dokument) if a.text.strip())


def sozdat(put: Path, tekst: str) -> None:
    """Создаёт НОВЫЙ документ. Существующий файл не перезаписывает никогда."""
    if put.exists():
        raise FileExistsError(put.name)
    if put.suffix.lower() == ".txt":
        with open(put, "x", encoding="utf-8") as f:  # «x» — только новый файл
            f.write(tekst)
        return
    import docx

    dokument = docx.Document()
    for abzac in (tekst or "").split("\n"):
        dokument.add_paragraph(abzac)
    with open(put, "xb") as f:
        dokument.save(f)


def zamenit_v_stroke(tekst: str, chto: str, na_chto: str) -> tuple[str, int]:
    """Заменяет слова в строке. Если точно не нашлось — без учёта заглавных букв
    («молоко» найдёт «Молоко», а замена тогда тоже начнётся с заглавной)."""
    if not chto:
        return tekst, 0
    skolko = tekst.count(chto)
    if skolko:
        return tekst.replace(chto, na_chto), skolko

    def zamena(sovpadenie):
        if sovpadenie.group(0)[:1].isupper() and na_chto:
            return na_chto[:1].upper() + na_chto[1:]
        return na_chto

    return re.subn(re.escape(chto), zamena, tekst, flags=re.IGNORECASE)


def est_li_tekst(put: Path, chto: str) -> bool:
    return bool(chto) and zamenit_v_stroke(prochitat(put), chto, "")[1] > 0


def zamenit(put: Path, chto: str, na_chto: str) -> int:
    """Заменяет текст в документе. Возвращает, сколько раз заменил."""
    if not chto:
        raise NeNajdenTekst("")
    if put.suffix.lower() == ".txt":
        tekst, skolko = zamenit_v_stroke(_chitat_txt(put), chto, na_chto)
        if not skolko:
            raise NeNajdenTekst(chto)
        put.write_text(tekst, encoding="utf-8")
        return skolko
    import docx

    dokument = docx.Document(str(put))
    skolko = 0
    for abzac in _abzacy_docx(dokument):
        novyj, raz = zamenit_v_stroke(abzac.text, chto, na_chto)
        if raz:
            skolko += raz
            # Текст кладём в первый кусочек абзаца (с его шрифтом), остальные очищаем
            if abzac.runs:
                abzac.runs[0].text = novyj
                for kusok in abzac.runs[1:]:
                    kusok.text = ""
            else:
                abzac.add_run(novyj)
    if not skolko:
        raise NeNajdenTekst(chto)
    dokument.save(str(put))
    return skolko


def dobavit(put: Path, tekst: str) -> None:
    """Дописывает текст в конец документа."""
    if put.suffix.lower() == ".txt":
        staryj = _chitat_txt(put)
        razdelitel = "" if not staryj or staryj.endswith("\n") else "\n"
        put.write_text(staryj + razdelitel + tekst + "\n", encoding="utf-8")
        return
    import docx

    dokument = docx.Document(str(put))
    for abzac in tekst.split("\n"):
        dokument.add_paragraph(abzac)
    dokument.save(str(put))
