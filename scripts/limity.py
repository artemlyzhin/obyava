#!/usr/bin/env python3
"""Проверяет рекламные тексты на лимиты и простые запреты площадки.

    python3 limity.py teksty.json                  Яндекс Директ
    python3 limity.py teksty.json --vk             ВКонтакте, подписчики или сайт
    python3 limity.py teksty.json --max            показы внутри MAX, из Директа или ВК
    python3 limity.py teksty.json --csv out.csv    ещё и таблица для переноса
    python3 limity.py --test                       проверка самого скрипта

Директ: {"заголовки_на_картинку": [], "заголовки": [], "тексты": [],
         "быстрые_ссылки": [], "уточнения": []}
ВК:     {"комплекты": [{"группа": "", "заголовок": "", "на_картинке": "", "текст": ""}]}
ВК, сайт: {"цель": "сайт", "комплекты": [{"группа": "", "заголовок": "", "на_картинке": "",
         "короткое": "", "длинное": "", "у_кнопки": ""}]}

Код возврата: 0 — можно отдавать, 1 — есть что исправить, 2 — файл не прочитан.
Смысл текста скрипт не оценивает. Нужен только Python 3.
"""
import csv
import json
import re
import sys

DIRECT = {  # раздел: (лимит знаков, лимит слова)
    "заголовки_на_картинку": (None, None),
    "заголовки": (56, 22),
    "тексты": (81, 23),
    "быстрые_ссылки": (30, None),
    "уточнения": (25, None),
}
MAX_TITLE, MAX_TEXT = 71, 107
DIRECT_MAX = {"заголовки_на_картинку": (None, None), "заголовки": (MAX_TITLE, None), "тексты": (MAX_TEXT, None)}
NARROW, NARROW_MAX = set('.,!:;"'), 15   # узкие знаки в тексте Директа идут сверх лимита
CALLOUTS_TOTAL = 132
VK_TITLE, VK_TITLE_SOFT, VK_TEXT, VK_EMOJI = 40, 25, 220, 5
VK_FIELDS = {  # цель: {поле: лимит}
    "подписчики": {"заголовок": VK_TITLE, "на_картинке": None, "текст": VK_TEXT},
    "сайт": {"заголовок": VK_TITLE, "на_картинке": None, "короткое": 90, "длинное": 300, "у_кнопки": 30},
}
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]")
SUPERLATIVE = re.compile(r"\b(сам(?:ый|ая|ое|ые|ого|ой|ых)|лучш(?:ий|ая|ее|ие|его|ей|их))\b|№\s*1\b", re.I)
FIRST_PERSON = re.compile(r"\b(я|мой|моя|моё|мое|мои|мне|меня)\b", re.I)


def common(text):
    """Общие проверки: (ошибки, подсказки)."""
    bad, hint = [], []
    if not text.strip():
        bad.append("пустая строка")
    if text != text.strip() or "  " in text:
        bad.append("лишний пробел")
    if re.search(r"([!?,;:])\1|\.{4,}|(?<!\.)\.\.(?!\.)", text):
        bad.append("повтор знака")
    caps = re.findall(r"\b[А-ЯЁ]{5,}\b", text)
    if caps:
        hint.append("заглавными: %s — можно только аббревиатуру" % ", ".join(caps))
    if SUPERLATIVE.search(text):
        hint.append("превосходная степень — нужно подтверждение")
    return bad, hint


def check_direct(data, limits=DIRECT):
    rows, notes, seen = [], [], {}
    for key in data:
        if key not in limits:
            notes.append(("bad", "неизвестный раздел «%s»" % key))
    for key, (limit, word) in limits.items():
        for i, text in enumerate(data.get(key, []), 1):
            bad, hint = common(text)
            n = len(text)
            if key == "тексты" and limits is DIRECT:
                narrow = sum(c in NARROW for c in text)
                n -= min(narrow, NARROW_MAX)
            if limit and n > limit:
                bad.append("длиннее на %d" % (n - limit))
            if word:
                long = [w for w in re.findall(r"[\w-]+", text) if len(w) > word]
                if long:
                    bad.append("слово длиннее %d: %s" % (word, ", ".join(long)))
            if EMOJI.search(text):
                bad.append("эмодзи")
            if key == "быстрые_ссылки" and re.search(r"[!?\[\]]", text):
                bad.append("в быстрой ссылке нельзя ! ? [ ]")
            low = text.strip().lower()
            if low in seen:
                bad.append("повтор: уже есть в «%s»" % seen[low])
            seen.setdefault(low, key)
            rows.append((key, i, text, n, limit, bad, hint))
    total = sum(len(t) for t in data.get("уточнения", []))
    if total > CALLOUTS_TOTAL:
        notes.append(("bad", "уточнения вместе %d знаков, можно %d" % (total, CALLOUTS_TOTAL)))
    if not rows:
        notes.append(("bad", "нет ни одного текста"))
    return rows, notes


def check_vk(data, in_max=False):
    rows, notes = [], []
    sets = data.get("комплекты")
    if not isinstance(sets, list) or not sets:
        return rows, [("bad", "нужен раздел «комплекты»: режим --vk ждёт другой формат, чем Директ")]
    goal = data.get("цель", "подписчики")
    if goal not in VK_FIELDS:
        return rows, [("bad", "цель «%s» неизвестна: «подписчики» или «сайт»" % goal)]
    fields = VK_FIELDS[goal]
    if in_max:
        goal, fields = "MAX", {"заголовок": MAX_TITLE, "на_картинке": None, "текст": MAX_TEXT}
    for i, item in enumerate(sets, 1):
        for key in item:
            if key not in fields and key != "группа":
                notes.append(("bad", "комплект %d: поле «%s» не подходит для цели «%s»" % (i, key, goal)))
        for key in fields:
            text = item.get(key, "")
            bad, hint = common(text)
            n, limit = len(text), fields[key]
            if limit and n > limit:
                bad.append("длиннее на %d" % (n - limit))
            if "×" in text:
                bad.append("знак × ВК не принимает, поставьте букву x")
            if key == "заголовок" and goal == "подписчики" and VK_TITLE_SOFT < n <= VK_TITLE:
                hint.append("после %d знаков может обрезаться" % VK_TITLE_SOFT)
            emoji = len(EMOJI.findall(text))
            if emoji > (VK_EMOJI if key in ("текст", "длинное") else 0):
                bad.append("эмодзи: %d" % emoji)
            if FIRST_PERSON.search(text):
                hint.append("«я/мой» — личную историю модерация не пропускает")
            if re.search(r"[:;]-?[)(]|\){2,}|\({2,}", text):
                bad.append("смайл скобками")
            rows.append(("%d. %s" % (i, key), i, text, n, limit, bad, hint))
        a, b = item.get("заголовок", ""), item.get("на_картинке", "")
        if a and a.strip().lower() == b.strip().lower():
            notes.append(("bad", "комплект %d: заголовок и надпись на картинке одинаковые" % i))
        short, full = item.get("короткое", "").strip().lower(), item.get("длинное", "").strip().lower()
        if short and full.startswith(short.rstrip(".!?")):
            notes.append(("bad", "комплект %d: длинное описание начинается с короткого, нужны две разные фразы" % i))
    return rows, notes


def check_max(data):
    """Из ВК идут цельные комплекты, из Директа — разделы, которые перемешиваются."""
    return check_vk(data, True) if "комплекты" in data else check_direct(data, DIRECT_MAX)


def report(rows, notes):
    block = None
    for key, _, text, n, limit, bad, hint in rows:
        if key != block:
            print("\n%s%s" % (key.replace("_", " "), " (лимит %d)" % limit if limit else ""))
            block = key
        print("  %3d  %s" % (n, text))
        for m in bad:
            print("       ИСПРАВИТЬ: " + m)
        for m in hint:
            print("       посмотреть: " + m)
    for _, m in notes:
        print("\nИСПРАВИТЬ: " + m)
    ok = not notes and not any(r[5] for r in rows)
    print("\n" + ("Лимиты в порядке." if ok else "Есть что исправить."))
    return ok


def selftest():
    def ok(data, vk=False, mx=False):
        rows, notes = (check_max if mx else check_vk if vk else check_direct)(data)
        return not notes and not any(r[5] for r in rows)

    line = lambda n: ("аб " * n)[:n - 1] + "а"
    vk = lambda **k: {"комплекты": [dict({"заголовок": "О кофе", "на_картинке": "Любите кофе?", "текст": "Вступайте."}, **k)]}
    site = lambda **k: {"цель": "сайт", "комплекты": [dict({"заголовок": "О кофе", "на_картинке": "Зёрна", "короткое": "Свежие зёрна.",
                                                            "длинное": "Выбирайте обжарку на сайте.", "у_кнопки": "Выбрать зёрна"}, **k)]}
    cases = [
        ("заголовок 56", ok({"заголовки": [line(56)]}), True),
        ("заголовок 57", ok({"заголовки": [line(57)]}), False),
        ("текст 81", ok({"тексты": [line(81)]}), True),
        ("текст 82", ok({"тексты": [line(82)]}), False),
        ("текст 81 и 3 узких", ok({"тексты": [line(81) + ".,:"]}), True),
        ("16 узких: один идёт в лимит", ok({"тексты": [line(65) + ".,:;" * 4]}), True),
        ("16 узких при 81", ok({"тексты": [line(81) + ".,:;" * 4]}), False),
        ("ссылка 30", ok({"быстрые_ссылки": [line(30)]}), True),
        ("ссылка 31", ok({"быстрые_ссылки": [line(31)]}), False),
        ("вопрос в ссылке", ok({"быстрые_ссылки": ["Сколько стоит?"]}), False),
        ("уточнение 26", ok({"уточнения": [line(26)]}), False),
        ("уточнения больше 132", ok({"уточнения": [line(22 + i % 3)[:-1] + str(i) for i in range(6)]}), False),
        ("слово 23 в заголовке", ok({"заголовки": ["а" * 23]}), False),
        ("повтор строки", ok({"заголовки": ["Окна"], "уточнения": ["окна"]}), False),
        ("неизвестный раздел", ok({"загаловки": ["Окна"]}), False),
        ("пустой файл", ok({}), False),
        ("ВК обычный", ok(vk(), True), True),
        ("ВК заголовок 41", ok(vk(заголовок=line(41)), True), False),
        ("ВК текст 220", ok(vk(текст=line(220)), True), True),
        ("ВК текст 221", ok(vk(текст=line(221)), True), False),
        ("ВК эмодзи в заголовке", ok(vk(заголовок="О кофе ☕"), True), False),
        ("ВК без текста", ok(vk(текст=""), True), False),
        ("сайт обычный", ok(site(), True), True),
        ("сайт короткое 90", ok(site(короткое=line(90)), True), True),
        ("сайт короткое 91", ok(site(короткое=line(91)), True), False),
        ("сайт длинное 301", ok(site(длинное=line(301)), True), False),
        ("сайт у кнопки 31", ok(site(у_кнопки=line(31)), True), False),
        ("сайт без длинного", ok(site(длинное=""), True), False),
        ("сайт: длинное повторяет короткое", ok(site(длинное="Свежие зёрна. И чашки."), True), False),
        ("сайт с полем подписчиков", ok(site(текст="Вступайте."), True), False),
        ("сайт: знак ×", ok(site(заголовок="Кофе × чай"), True), False),
        ("неизвестная цель", ok(dict(site(), цель="заявки"), True), False),
        ("MAX Директ 71 и 107", ok({"заголовки": [line(71)], "тексты": [line(107)]}, mx=True), True),
        ("MAX Директ заголовок 72", ok({"заголовки": [line(72)]}, mx=True), False),
        ("MAX Директ текст 107 и точка", ok({"тексты": [line(107) + "."]}, mx=True), False),
        ("MAX Директ: быстрых ссылок нет", ok({"заголовки": ["Окна"], "быстрые_ссылки": ["Цены"]}, mx=True), False),
        ("MAX ВК 71 и 107", ok(vk(заголовок=line(71), текст=line(107)), mx=True), True),
        ("MAX ВК заголовок 72", ok(vk(заголовок=line(72)), mx=True), False),
        ("MAX ВК текст 108", ok(vk(текст=line(108)), mx=True), False),
        ("заголовок 71 без --max", ok({"заголовки": [line(71)]}), False),
        ("файл Директа с --vk", ok({"заголовки": ["Окна"]}, True), False),
    ]
    failed = [name for name, got, want in cases if got != want]
    print("Проверок: %d, ошибок: %d%s" % (len(cases), len(failed), " — " + "; ".join(failed) if failed else ""))
    return not failed


def main(args):
    if "--test" in args:
        return 0 if selftest() else 1
    vk = "--vk" in args or "--вк" in args
    mx = "--max" in args or "--макс" in args
    if vk and mx:
        print("Выберите одно: --vk или --max.")
        return 2
    check = check_max if mx else check_vk if vk else check_direct
    args = [a for a in args if a not in ("--vk", "--вк", "--max", "--макс")]
    out = None
    if "--csv" in args:
        i = args.index("--csv")
        if i + 1 >= len(args):
            print("После --csv нужно имя файла.")
            return 2
        out = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__)
        return 2
    try:
        with open(args[0], encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("нужен объект с разделами")
        rows, notes = check(data)
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print("Не удалось прочитать файл: %s" % e)
        return 2
    ok = report(rows, notes)
    if out and ok:
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Раздел", "№", "Текст", "Знаков", "Лимит"])
            w.writerows((r[0].replace("_", " "), r[1], r[2], r[3], r[4] or "") for r in rows)
        print("Таблица: " + out)
    elif out:
        print("Таблица не создана: сначала исправьте тексты.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
