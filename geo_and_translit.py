"""Transliteration, archival spelling variants (Cyrillic/Polish/German-Yiddish), and geographic database routing for KinshipDesk v0.7."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus


# ---------------- Transliteration & Archival Spelling Variants ----------------

CYR_TO_POLISH_MAP = {
    "а": "a", "б": "b", "в": "w", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "ż", "з": "z", "и": "i", "й": "j", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "ch", "ц": "c", "ч": "cz", "ш": "sz", "щ": "szcz",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "ju", "я": "ja",
    "і": "i", "ї": "ji", "є": "je", "ґ": "g",
}

CYR_TO_LATIN_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "і": "i", "ї": "yi", "є": "ye", "ґ": "g",
}

POLISH_DIACRITIC_ASCII = str.maketrans({
    "ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n", "ó": "o", "ś": "s", "ź": "z", "ż": "z",
    "Ą": "A", "Ć": "C", "Ę": "E", "Ł": "L", "Ń": "N", "Ó": "O", "Ś": "S", "Ź": "Z", "Ż": "Z",
})


def _has_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁёІіЇїЄєҐґ]", text or ""))


def _cap_like(word: str, template: str) -> str:
    if not word:
        return word
    if template and template[0].isupper():
        return word[0].upper() + word[1:]
    return word


def _cyr_to_polish_core(token: str) -> str:
    low = token.lower()
    # Handle typical Polish-style endings and digraphs first
    if low.endswith("ский"):
        stem = _cyr_to_polish_core(low[:-4])
        return _cap_like(stem + "ski", token)
    if low.endswith("ская"):
        stem = _cyr_to_polish_core(low[:-4])
        return _cap_like(stem + "ska", token)
    if low.endswith("цкий"):
        stem = _cyr_to_polish_core(low[:-4])
        return _cap_like(stem + "cki", token)
    if low.endswith("цкая"):
        stem = _cyr_to_polish_core(low[:-4])
        return _cap_like(stem + "cka", token)
    if low.endswith("ий"):
        stem = _cyr_to_polish_core(low[:-2])
        return _cap_like(stem + "i", token)
    if low.endswith("ый"):
        stem = _cyr_to_polish_core(low[:-2])
        return _cap_like(stem + "y", token)

    out: List[str] = []
    i = 0
    while i < len(low):
        if low[i : i + 3] == "ржи":
            out.append("rzy")
            i += 3
            continue
        if low[i : i + 2] == "рж":
            out.append("rz")
            i += 2
            continue
        if low[i : i + 2] == "ей":
            out.append("ej")
            i += 2
            continue
        if low[i : i + 2] == "ай":
            out.append("aj")
            i += 2
            continue
        if low[i : i + 2] == "кс":
            out.append("ks")
            i += 2
            continue
        ch = low[i]
        out.append(CYR_TO_POLISH_MAP.get(ch, ch))
        i += 1
    return _cap_like("".join(out), token)


def _cyr_to_latin_core(token: str) -> str:
    low = token.lower()
    if low.endswith("ский"):
        stem = _cyr_to_latin_core(low[:-4])
        return _cap_like(stem + "sky", token)
    if low.endswith("цкий"):
        stem = _cyr_to_latin_core(low[:-4])
        return _cap_like(stem + "tsky", token)
    out = []
    i = 0
    while i < len(low):
        if low[i : i + 2] == "ей":
            out.append("ei")
            i += 2
            continue
        if low[i : i + 2] == "ай":
            out.append("ai")
            i += 2
            continue
        ch = low[i]
        out.append(CYR_TO_LATIN_MAP.get(ch, ch))
        i += 1
    return _cap_like("".join(out), token)


def _generate_latin_archival_variants(base_latin: str, orig_cyr: str = "") -> List[str]:
    """Generate practical Polish / German-Yiddish / English archival spelling variants."""
    res: List[str] = []

    def add(v: str):
        v = v.strip()
        if len(v) >= 2 and v not in res:
            res.append(v)

    add(base_latin)
    ascii_ver = base_latin.translate(POLISH_DIACRITIC_ASCII)
    add(ascii_ver)

    low_cyr = (orig_cyr or "").lower()
    # 1. Polish 'rz' / 'рж' archival drift: Pokarzewski -> Pokarjewski, Pokarjewsky, Pokargewski, Pokarzhevsky
    if "rz" in ascii_ver.lower():
        add(re.sub(r"rz", "rj", ascii_ver, flags=re.IGNORECASE))
        add(re.sub(r"rz", "rg", ascii_ver, flags=re.IGNORECASE))
        add(re.sub(r"rz", "rzh", ascii_ver, flags=re.IGNORECASE))
        if ascii_ver.lower().endswith("ski"):
            add(re.sub(r"rz", "rj", ascii_ver[:-3] + "sky", flags=re.IGNORECASE))
            add(re.sub(r"rz", "rg", ascii_ver[:-3] + "sky", flags=re.IGNORECASE))

    # 2. Polish -ski / -sky / -cki / -cky and -w- / -v- swaps
    for cand in list(res):
        if cand.lower().endswith("ski"):
            add(cand[:-3] + "sky")
        elif cand.lower().endswith("sky"):
            add(cand[:-3] + "ski")
        if cand.lower().endswith("cki"):
            add(cand[:-3] + "tsky")
        if "w" in cand.lower():
            add(cand.replace("w", "v").replace("W", "V"))
        elif "v" in cand.lower():
            add(cand.replace("v", "w").replace("V", "W"))

    # 3. German / Ashkenazi / Yiddish phonetic drift:
    #    Geizenblozen -> Geisenblosen, Geizenblasen, Geisenblasen, Geyzenblozen, Heisenblosen
    if orig_cyr:
        lat = _cyr_to_latin_core(orig_cyr)
        add(lat)
        # ei / ey / ej
        if "ej" in ascii_ver.lower():
            ei_ver = re.sub(r"ej", "ei", ascii_ver, flags=re.IGNORECASE)
            if not ascii_ver.lower().endswith(("ski", "cki", "ska", "cka")):
                res.insert(0, ei_ver)
            else:
                add(ei_ver)
            add(re.sub(r"ej", "ey", ascii_ver, flags=re.IGNORECASE))
        if "ei" in lat.lower():
            add(re.sub(r"ei", "ey", lat, flags=re.IGNORECASE))
            add(re.sub(r"ei", "aj", lat, flags=re.IGNORECASE))

    # Polish ń diacritic for -nski early
    if "nski" in ascii_ver.lower():
        add(re.sub(r"nski$", "ński", ascii_ver, flags=re.IGNORECASE))

    # z <-> s (only standalone z, never inside Polish digraphs sz/cz/rz), o <-> a (e.g. blozen -> blasen), g <-> h
    seed_pool = list(res[:6])
    for cand in seed_pool:
        standalone_z = re.search(r"(?<![scrgSCGR])z", cand, flags=re.IGNORECASE)
        if standalone_z:
            s_ver = re.sub(r"(?<![scrgSCGR])z", lambda m: "S" if m.group(0).isupper() else "s", cand, flags=re.IGNORECASE)
            if s_ver != cand:
                add(s_ver)
                if "o" in cand.lower() and not cand.lower().endswith(("ow", "ov")):
                    idx = cand.lower().rfind("o")
                    if idx >= 2:
                        add(cand[:idx] + "a" + cand[idx + 1 :])
                        add(s_ver[:idx] + "a" + s_ver[idx + 1 :])
                        # Also mixed first-z / last-s variant (e.g., Geizenblasen)
                        tail = cand[idx + 1 :]
                        if "z" in tail.lower():
                            add(cand[:idx] + "a" + re.sub(r"z", "s", tail, flags=re.IGNORECASE))
        elif "s" in cand.lower() and not re.search(r"(sz|sh|sch|ski|sky)", cand, flags=re.IGNORECASE):
            add(cand.replace("s", "z").replace("S", "Z"))

        if cand.startswith("G"):
            add("H" + cand[1:])
        if "kh" in cand.lower():
            add(re.sub(r"kh", "ch", cand, flags=re.IGNORECASE))
            add(re.sub(r"kh", "h", cand, flags=re.IGNORECASE))
        if "sh" in cand.lower() and "shch" not in cand.lower():
            add(re.sub(r"sh", "sch", cand, flags=re.IGNORECASE))
            add(re.sub(r"sh", "sz", cand, flags=re.IGNORECASE))
        if "zh" in cand.lower():
            add(re.sub(r"zh", "z", cand, flags=re.IGNORECASE))
            add(re.sub(r"zh", "j", cand, flags=re.IGNORECASE))

    # Polish ń / ż / ł diacritic forms for -nski
    if "nski" in ascii_ver.lower():
        add(re.sub(r"nski$", "ński", ascii_ver, flags=re.IGNORECASE))
    if "rż" in low_cyr or "рж" in low_cyr:
        add(re.sub(r"rz", "rż", ascii_ver, flags=re.IGNORECASE))

    return res[:14]




def _latin_to_cyrillic_core(token: str) -> List[str]:
    """Transliterate Polish / German / Latin surname to practical Russian Cyrillic archival variants."""
    low = token.lower()
    end_cyr = ""
    stem_lat = low
    if low.endswith("ski") or low.endswith("sky"):
        stem_lat = low[:-3]
        end_cyr = "ский"
    elif low.endswith("ska"):
        stem_lat = low[:-3]
        end_cyr = "ская"
    elif low.endswith("cki") or low.endswith("cky"):
        stem_lat = low[:-3]
        end_cyr = "цкий"
    elif low.endswith("cka"):
        stem_lat = low[:-3]
        end_cyr = "цкая"
    elif low.endswith("wicz") or low.endswith("vich"):
        stem_lat = low[:-4]
        end_cyr = "вич"

    def conv(s: str) -> str:
        out: List[str] = []
        i = 0
        n = len(s)
        while i < n:
            if s[i : i + 4] == "szcz":
                out.append("щ"); i += 4; continue
            if s[i : i + 4] == "shch":
                out.append("щ"); i += 4; continue
            if s[i : i + 3] == "sch":
                out.append("ш"); i += 3; continue
            if s[i : i + 3] == "rzy":
                out.append("ржи"); i += 3; continue
            if s[i : i + 2] == "sz" or s[i : i + 2] == "sh":
                out.append("ш"); i += 2; continue
            if s[i : i + 2] == "cz":
                out.append("ч"); i += 2; continue
            if s[i : i + 2] == "ch" or s[i : i + 2] == "kh":
                out.append("х"); i += 2; continue
            if s[i : i + 2] == "rz" or s[i : i + 2] == "rż":
                out.append("рж"); i += 2; continue
            if s[i : i + 2] == "zh":
                out.append("ж"); i += 2; continue
            if s[i : i + 2] == "tz" or s[i : i + 2] == "ts":
                out.append("ц"); i += 2; continue
            if s[i : i + 2] == "dz":
                out.append("дз"); i += 2; continue
            if s[i : i + 2] == "dż":
                out.append("дж"); i += 2; continue
            if s[i : i + 2] in ("ei", "ey", "ej"):
                out.append("ей"); i += 2; continue
            if s[i : i + 2] in ("ai", "ay", "aj"):
                out.append("ай"); i += 2; continue
            if s[i : i + 2] == "ja" or s[i : i + 2] == "ya":
                out.append("я"); i += 2; continue
            if s[i : i + 2] == "ju" or s[i : i + 2] == "yu":
                out.append("ю"); i += 2; continue
            if s[i : i + 2] == "je" or s[i : i + 2] == "ye":
                out.append("е"); i += 2; continue
            if s[i : i + 2] == "ie":
                out.append("е"); i += 2; continue
            if s[i : i + 2] == "ia":
                out.append("я"); i += 2; continue
            ch = s[i]
            m = {
                "a": "а", "ą": "он", "b": "б", "c": "ц", "ć": "ць", "d": "д",
                "e": "е", "ę": "ен", "f": "ф", "g": "г", "h": "г", "i": "и",
                "j": "й", "k": "к", "l": "л", "ł": "л", "m": "м", "n": "н",
                "ń": "нь", "o": "о", "ó": "у", "p": "п", "q": "к", "r": "р",
                "s": "с", "ś": "сь", "t": "т", "u": "у", "v": "в", "w": "в",
                "x": "кс", "y": "ы", "z": "з", "ź": "зь", "ż": "ж",
            }
            out.append(m.get(ch, ch))
            i += 1
        return "".join(out)

    base_cyr = conv(stem_lat) + end_cyr
    # Soft 'l' before -ский/-ская in Polish surnames like Skulski -> Скульский
    variants: List[str] = []

    def add(v: str):
        v = _cap_like(v, token)
        if v and v not in variants:
            variants.append(v)

    if end_cyr in ("ский", "ская") and stem_lat.endswith("l") and not stem_lat.endswith("ł"):
        add(conv(stem_lat) + "ь" + end_cyr)
    add(base_cyr)
    if end_cyr == "ская":
        masc = (conv(stem_lat) + "ьский") if (stem_lat.endswith("l") and not stem_lat.endswith("ł")) else (conv(stem_lat) + "ский")
        add(masc)
    elif end_cyr == "цкая":
        add(conv(stem_lat) + "цкий")
    if "нь" in base_cyr:
        add(base_cyr.replace("нь", "н"))
    if "сь" in base_cyr:
        add(base_cyr.replace("сь", "с"))
    return variants


def generate_multilingual_variants(surname: str, maiden_surname: str = "") -> Dict[str, Any]:
    """Return both Cyrillic and Polish/German/Latin archival surname variants."""
    bases: List[str] = []
    for raw in (surname, maiden_surname):
        for token in re.split(r"[\s(),/]+", raw or ""):
            token = token.strip()
            if len(token) >= 2 and token not in bases:
                bases.append(token)

    cyrillic: List[str] = []
    latin_polish: List[str] = []

    def add_cyr(v: str):
        v = v.strip()
        if v and v not in cyrillic:
            cyrillic.append(v)

    def add_lat(v: str):
        v = v.strip()
        if v and v not in latin_polish:
            latin_polish.append(v)

    for base in bases:
        if _has_cyrillic(base):
            add_cyr(base)
            if "ё" in base.lower():
                add_cyr(base.replace("ё", "е").replace("Ё", "Е"))
            if "е" in base.lower():
                idx = base.lower().find("е")
                if idx >= 1:
                    add_cyr(base[:idx] + ("Ё" if base[idx].isupper() else "ё") + base[idx + 1 :])
                    add_cyr(base[:idx] + ("И" if base[idx].isupper() else "и") + base[idx + 1 :])
            if "и" in base.lower():
                idx = base.lower().find("и")
                if idx >= 1:
                    add_cyr(base[:idx] + ("Е" if base[idx].isupper() else "е") + base[idx + 1 :])
            low = base.lower()
            masc_base = base
            if low.endswith("ова") or low.endswith("ева") or low.endswith("ёва") or low.endswith("ина"):
                masc_base = base[:-1]
                add_cyr(masc_base)
            elif low.endswith("ская") or low.endswith("цкая"):
                masc_base = base[:-2] + "ий"
                add_cyr(masc_base)
            elif low.endswith("ев"):
                add_cyr(base[:-2] + "ёв")
                add_cyr(base[:-2] + "ов")
            elif low.endswith("ов"):
                add_cyr(base[:-2] + "ев")

            pol_primary = _cyr_to_polish_core(masc_base)
            for lv in _generate_latin_archival_variants(pol_primary, orig_cyr=masc_base):
                add_lat(lv)
        else:
            # Input is already Latin: generate Cyrillic transliteration first, then Latin variants
            for cv in _latin_to_cyrillic_core(base):
                add_cyr(cv)
            for lv in _generate_latin_archival_variants(base, orig_cyr=""):
                add_lat(lv)

    primary_polish = latin_polish[0].translate(POLISH_DIACRITIC_ASCII) if latin_polish else (bases[0] if bases else "")
    return {
        "cyrillic": cyrillic[:10],
        "latin_polish": latin_polish[:12],
        "primary_polish": primary_polish,
    }


# ---------------- Geographic Auto-Routing ----------------

REGION_LABELS: Dict[str, str] = {
    "ru": "Россия / РФ",
    "ua": "Украина",
    "pl": "Польша / Западные губ.",
    "by_lt_md": "Беларусь / Прибалтика / Молдова",
    "ca": "Центральная Азия",
    "jewish": "Еврейская генеалогия",
}

REGION_PATTERNS: Dict[str, List[str]] = {
    "ua": [
        r"\bукраин", r"\bukrain", r"\bкиев", r"\bkyiv", r"\bkiev", r"\bодесс", r"\bodess",
        r"\bхарьков", r"\bkhark", r"\bполтав", r"\bpoltav", r"\bчерниг", r"\bжитомир",
        r"\bвинниц", r"\bволын", r"\bподол", r"\bкаменец", r"\bхмельниц", r"\bпроскуров",
        r"\bчеркас", r"\bканев", r"\bуман", r"\bбердичев", r"\bекатеринослав", r"\bднепр",
        r"\bхерсон", r"\bниколаев", r"\bзапорож", r"\bалександровск", r"\bльвов", r"\blviv",
        r"\blwow", r"\bгалиц", r"\bgalic", r"\bтернопол", r"\bстанислав", r"\bивано-франк",
        r"\bровн", r"\bлуцк", r"\bчерновц", r"\bбуковин", r"\bсумск", r"\bсумы", r"\bдонецк",
        r"\bлуганск", r"\bкрым", r"\bтаврич", r"\bсимферопол", r"\bсевастопол", r"\bмариупол",
        r"\bкременчуг", r"\bелисаветград", r"\bкировоград", r"\bкропивницк",
    ],
    "pl": [
        r"\bпольш", r"\bpoland", r"\bpolsk", r"\bваршав", r"\bwarsaw", r"\bwarszaw",
        r"\bкраков", r"\bkrak", r"\bпознан", r"\bpoznan", r"\bлюблин", r"\blublin",
        r"\bлодз", r"\blodz", r"\bцарств\w*\s+польск", r"\bпривислин", r"\bгалиц", r"\bgalic",
        r"\bволын", r"\bподол", r"\bгродн", r"\bвилен", r"\bвильн", r"\bбелосток", r"\bbialystok",
        r"\bкалиш", r"\bрадом", r"\bкельц", r"\bпетрков", r"\bсувалк", r"\bседлец", r"\bплоцк",
        r"\bломж", r"\bльвов", r"\blwow", r"\bперемышл", r"\bprzemysl", r"\bвеликопольш",
        r"\bпомор", r"\bкуяв", r"\bгданьск", r"\bторун", r"\bбыдгощ",
    ],
    "by_lt_md": [
        r"\bбеларус", r"\bбелорусс", r"\bbelarus", r"\bминск", r"\bгомел", r"\bмогилев",
        r"\bвитебск", r"\bбрест", r"\bгродн", r"\bбобруйск", r"\bпинск", r"\bслуцк", r"\bорша",
        r"\bлитв", r"\blithuan", r"\bвильн", r"\bковн", r"\bкаунас", r"\bшавл",
        r"\bлатв", r"\blatvia", r"\bриг[аеуи]", r"\bдвинск", r"\bдаугавпилс", r"\bлибав",
        r"\bмолдов", r"\bмолдав", r"\bmoldov", r"\bбессараб", r"\bкишинев", r"\bкишинёв",
        r"\bтираспол", r"\bбендер", r"\bбельц", r"\bсорок[иа]", r"\bоргеев",
    ],
    "ru": [
        r"\bросси", r"\bрф\b", r"\bрсфср", r"\brussia", r"\bмоскв", r"\bпетербург", r"\bленинград",
        r"\bпетроград", r"\bтамбов", r"\bпенз", r"\bкузнецк", r"\bсаратов", r"\bсамар", r"\bсимбирск",
        r"\bульяновск", r"\bказан", r"\bтатарстан", r"\bперм", r"\bвятк", r"\bвятск", r"\bкиров",
        r"\bворонеж", r"\bкурск", r"\bор[её]л", r"\bорловск", r"\bтул[аеуь]", r"\bрязан", r"\bкалуг",
        r"\bсмоленск", r"\bтвер", r"\bярослав", r"\bкостром", r"\bвладимир", r"\bнижегород", r"\bгорьк",
        r"\bастрахан", r"\bволгоград", r"\bцарицын", r"\bсталинград", r"\bростов", r"\bкраснодар",
        r"\bкубан", r"\bставропол", r"\bоренбург", r"\bуфа", r"\bбашкир", r"\bекатеринбург",
        r"\bсвердловск", r"\bчелябинск", r"\bтюмен", r"\bомск", r"\bтомск", r"\bновосибирск",
        r"\bиркутск", r"\bкрасноярск", r"\bякутск", r"\bхабаровск", r"\bвладивосток", r"\bархангел",
        r"\bвологод", r"\bновгород", r"\bпсков", r"\bдонск", r"\bобласть\s+войска\s+донского",
    ],
    "ca": [
        r"\bказахстан", r"\bkazakhstan", r"\bалмат", r"\bалма-ат", r"\bверн[ыо]й", r"\bсемиреч",
        r"\bакмол", r"\bкараганд", r"\bсемипалатинск", r"\bпавлодар", r"\bкостанай", r"\bкустанай",
        r"\bпетропавловск", r"\bуральск", r"\bчимкент", r"\bшымкент", r"\bтараз", r"\bджамбул",
        r"\bузбекистан", r"\buzbekistan", r"\bташкент", r"\bсамарканд", r"\bбухар", r"\bферган",
        r"\bкоканд", r"\bандижан", r"\bтуркестан",
        r"\bкиргиз", r"\bкыргыз", r"\bkyrgyz", r"\bбишкек", r"\bфрунзе", r"\bпишпек", r"\bош\b",
    ],
    "jewish": [
        r"\bеврей", r"\bиуде", r"\bjew", r"\bсинагог", r"\bраввин", r"\bместечк", r"\bчерта\s+оседлост",
        r"\bизраил", r"\bisrael", r"\bхайф", r"\bтель-авив", r"\bиерусалим", r"\bафула", r"\bшоа\b",
        r"\bхолокост", r"\bгетто", r"\bяд\s+вашем", r"\bмацев", r"\bкагал",
    ],
}


def detect_geo_regions(
    places: List[str],
    notes: str = "",
    religion_ethnicity: str = "",
    has_jewishgen_account: bool = True,
) -> Dict[str, Any]:
    """Infer relevant geographic & confessional regions from person + family context."""
    blob = " | ".join(x for x in (places + [notes, religion_ethnicity]) if x).lower()
    regions: List[str] = []
    for code, patterns in REGION_PATTERNS.items():
        if any(re.search(pat, blob, flags=re.IGNORECASE) for pat in patterns):
            regions.append(code)

    # Historical Polish-Ukrainian/Belarusian overlap:
    # Galicia/Volhynia/Podolia/Grodno/Vilna already trigger both 'pl' and 'ua'/'by_lt_md' above.
    geo_unknown = not any(r in ("ru", "ua", "pl", "by_lt_md", "ca") for r in regions)
    if has_jewishgen_account and "jewish" not in regions:
        # Keep Jewish databases easily visible if user enabled JewishGen account
        pass

    return {
        "regions": regions,
        "labels": [REGION_LABELS[r] for r in regions if r in REGION_LABELS],
        "geo_unknown": geo_unknown,
    }


# ---------------- Unified Database Registry & Quick-Search Links ----------------

def build_routed_databases(
    given_name: str,
    surname: str,
    maiden_surname: str = "",
    birth_year: Optional[int] = None,
    birth_place: str = "",
    death_place: str = "",
    residence_place: str = "",
    notes: str = "",
    religion_ethnicity: str = "",
    family_places: Optional[List[str]] = None,
    has_familysearch_account: bool = True,
    has_jewishgen_account: bool = True,
    has_myheritage_account: bool = True,
) -> Dict[str, Any]:
    """Build geo-routed Quick Search buttons + structured database list for the CLI agent (agy)."""
    variants_info = generate_multilingual_variants(surname, maiden_surname)
    geo = detect_geo_regions(
        places=[birth_place, death_place, residence_place] + (family_places or []),
        notes=notes,
        religion_ethnicity=religion_ethnicity,
        has_jewishgen_account=has_jewishgen_account,
    )
    active_regions = set(geo["regions"])

    surn = (maiden_surname or surname or "").strip()
    parts = [p for p in (given_name or "").split() if p]
    first = parts[0] if parts else ""
    patr = parts[1] if len(parts) > 1 else ""
    full_q = " ".join(x for x in (surn, first, patr) if x).strip()
    year_q = str(birth_year) if birth_year else ""
    place_q = (birth_place or residence_place or death_place or "").strip()
    pol_surn = variants_info["primary_polish"] or surn
    lat_first = _cap_like(_cyr_to_latin_core(first), first) if (first and _has_cyrillic(first)) else first
    lat_place = _cyr_to_latin_core(place_q) if (place_q and _has_cyrillic(place_q)) else place_q

    # Each entry: id, source, url, regions (set or {"all"}), agy_searchable, agy_hint, category
    all_dbs: List[Dict[str, Any]] = [
        # ---- Core / All-ex-USSR ----
        {
            "id": "yandex_archive",
            "source": "Яндекс Архивы (ИИ-поиск)",
            "url": f"https://yandex.ru/archive/search?text={quote_plus(full_q + (' ' + year_q if year_q else '') + (' ' + place_q if place_q else ''))}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "Яндекс Архивы (`yandex.ru/archive` — ИИ-расшифровка метрических книг РФ и части дел Казахстана/губерний)",
            "group": "core",
        },
        {
            "id": "vgd",
            "source": "ВГД (форум и расшифровки)",
            "url": f"https://www.google.com/search?q={quote_plus('site:forum.vgd.ru ' + surn + (' ' + place_q if place_q else ''))}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "ВГД (`site:forum.vgd.ru` — волонтёрские расшифровки метрик, исповедок и региональные ветки)",
            "group": "core",
        },
        {
            "id": "familio",
            "source": "Familio (места и справочники)",
            "url": f"https://www.google.com/search?q={quote_plus('site:familio.org ' + surn + (' ' + place_q if place_q else ''))}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "Familio (`site:familio.org` — исторические уезды, волости, приходы и проиндексированные справочники)",
            "group": "core",
        },
        {
            "id": "pamyat_naroda",
            "source": "Память народа (ВОВ 1941–1945)",
            "url": f"https://pamyat-naroda.ru/heroes/?last_name={quote_plus(surn)}&first_name={quote_plus(first)}&middle_name={quote_plus(patr)}&date_birth={quote_plus(year_q)}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "Память народа (`pamyat-naroda.ru` — ВОВ 1941–1945)",
            "group": "core",
        },
        {
            "id": "gwar",
            "source": "ГВАР (Первая мировая 1914–1918)",
            "url": f"https://gwar.mil.ru/heroes/?last_name={quote_plus(surn)}&first_name={quote_plus(first)}&middle_name={quote_plus(patr)}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "ГВАР (`gwar.mil.ru` — Первая мировая война 1914–1918)",
            "group": "core",
        },
        {
            "id": "openlist",
            "source": "Открытый список (репрессии)",
            "url": f"https://ru.openlist.wiki/index.php?search={quote_plus(full_q)}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "Открытый список (`ru.openlist.wiki` — политические репрессии)",
            "group": "core",
        },
        {
            "id": "google_archive",
            "source": "Google / Архивный поиск",
            "url": f"https://www.google.com/search?q={quote_plus(full_q + (' ' + year_q if year_q else '') + (' ' + place_q if place_q else ''))}",
            "regions": {"all"},
            "agy_searchable": True,
            "agy_hint": "Общий веб-поиск по архивным описям и публикациям",
            "group": "core",
        },

        # ---- Russia / Imperial Russia Transcriptions ----
        {
            "id": "velikie_opisi",
            "source": "Великія описи (волонтёрская АИС)",
            "url": f"https://www.google.com/search?q={quote_plus('site:inv.velikie.org ' + surn + (' ' + place_q if place_q else ''))}",
            "regions": {"ru", "by_lt_md", "ua", "ca"},
            "agy_searchable": True,
            "agy_hint": "Великія описи (`inv.velikie.org` / `site:inv.velikie.org` — 3,3+ млн заголовков дел, Крестьянский банк РГИА, метрики, «Землевладельцы-1905»)",
            "group": "ru",
        },
        {
            "id": "nashi_predki",
            "source": "НашиПредки (индексация метрик)",
            "url": f"https://www.google.com/search?q={quote_plus('site:nashipredki.com ' + surn + (' ' + place_q if place_q else ''))}",
            "regions": {"ru", "by_lt_md", "ua"},
            "agy_searchable": True,
            "agy_hint": "НашиПредки (`nashipredki.com` / `site:nashipredki.com` — индексированные метрические книги, ревизии и приходы)",
            "group": "ru",
        },
        {
            "id": "svrt",
            "source": "СВРТ (волонтёрские базы)",
            "url": f"https://www.google.com/search?q={quote_plus('site:svrt.ru ' + surn + (' ' + first if first else ''))}",
            "regions": {"ru", "by_lt_md", "ua"},
            "agy_searchable": True,
            "agy_hint": "СВРТ (`site:svrt.ru` — базы по ПМВ, региональные метрики и списки)",
            "group": "ru",
        },
        {
            "id": "duhovenstvo",
            "source": "Духовенство РПЦ (метрики/клир)",
            "url": f"https://www.google.com/search?q={quote_plus('site:pravoslavnoe-duhovenstvo.ru ' + surn + (' ' + place_q if place_q else ''))}",
            "regions": {"ru", "ua", "by_lt_md"},
            "agy_searchable": True,
            "agy_hint": "Духовенство РПЦ (`site:pravoslavnoe-duhovenstvo.ru` — метрические книги, клировые ведомости, справочники духовенства)",
            "group": "ru",
        },
        {
            "id": "ria1914",
            "source": "Офицеры РИА 1914 (ПМВ)",
            "url": f"https://www.ria1914.info/index.php?search={quote_plus(surn)}",
            "regions": {"ru", "ua", "by_lt_md", "pl", "ca"},
            "agy_searchable": True,
            "agy_hint": "Офицеры РИА (`www.ria1914.info` / `site:ria1914.info` — открытая база и фотоархив офицеров Русской Императорской Армии, Георгиевских кавалеров и формирований ПМВ)",
            "group": "ru",
            "era_min_birth": 1840,
            "era_max_birth": 1901,
        },
        {
            "id": "inkeri_rep",
            "source": "Инкери.ру (репрессии финнов)",
            "url": f"https://www.google.com/search?q={quote_plus('site:www.inkeri.ru/rep/peoples ' + surn)}",
            "regions": {"ru"},
            "agy_searchable": True,
            "agy_hint": "Инкери.ру (`site:www.inkeri.ru/rep/peoples` / `inkeri.ru/rep/` — открытая база репрессированных финнов и ингерманландцев в СССР, карточки на русском и финском языках)",
            "group": "ru",
            "era_min_birth": 1860,
            "era_max_birth": 1940,
        },

        # ---- Ukraine / Belarus / Moldova / Baltics ----
        {
            "id": "archival_name",
            "source": "Archival.name (32+ млн ИИ-записей)",
            "url": f"https://archival.name/ru/?q={quote_plus(surn)}",
            "regions": {"ua", "by_lt_md", "ru", "jewish"},
            "agy_searchable": True,
            "agy_hint": "Archival.name (`archival.name/ru/` — 32+ млн ИИ-расшифрованных записей и описей по Украине, Беларуси, Молдове, Прибалтике, РФ и еврейским фондам; искать на кириллице и латинице)",
            "group": "ua",
        },
        {
            "id": "pra_in_ua",
            "source": "PRA.in.ua (жители Украины 1650–1920)",
            "url": f"https://www.pra.in.ua/uk/search/filter?lastname={quote_plus(surn)}&firstname={quote_plus(first)}",
            "regions": {"ua"},
            "agy_searchable": True,
            "agy_hint": "PRA.in.ua (`pra.in.ua` / `site:pra.in.ua` — открытая база жителей Украины 1650–1920 гг. из метрик и ревизий)",
            "group": "ua",
        },
        {
            "id": "ridni_catalog",
            "source": "Каталог Ridni (метрики Украины)",
            "url": f"https://www.google.com/search?q={quote_plus('site:ridni.org ' + (place_q or surn))}",
            "regions": {"ua"},
            "agy_searchable": True,
            "agy_hint": "Каталог Ridni (`ridni.org/catalog/` / `site:ridni.org` — сводный каталог 1+ млн метрических книг Украины для поиска фондов и приходов)",
            "group": "ua",
        },
        {
            "id": "uaroots",
            "source": "UARoots.com.ua (вход Google)",
            "url": "https://uaroots.com.ua/",
            "regions": {"ua"},
            "agy_searchable": False,
            "agy_hint": "UARoots (`uaroots.com.ua` — украинская база, просмотр результатов в браузере после входа через Google; дать рекомендацию пользователю в отчёте)",
            "group": "ua",
        },
        {
            "id": "zhnivo_by",
            "source": "Жніво (базы Беларуси, 14+ млн)",
            "url": "https://db.zhnivo.com/by/belarus-genealogical-databases/",
            "copy_text": surn,
            "regions": {"by_lt_md", "pl"},
            "agy_searchable": False,
            "agy_hint": "Жніво (`db.zhnivo.com/by/belarus-genealogical-databases/` — 14+ млн записей по Беларуси, Виленской, Гродненской, Минской, Могилёвской, Витебской и Смоленской губ.; автоматический парсинг запрещён правилами сайта — НЕ парсить ботом, а добавить в отчёт как приоритетную ссылку для ручной проверки пользователем на русском с масками `*` и `|`)",
            "group": "ua",
        },
        {
            "id": "partizany_by",
            "source": "Партизаны Беларуси (1941–1944)",
            "url": f"https://partizany.by/search/?search=advanced&is_advanced=y&surname={quote_plus(surn)}&name={quote_plus(first)}",
            "regions": {"by_lt_md", "ua", "ru", "pl", "jewish"},
            "agy_searchable": True,
            "agy_hint": "Партизаны Беларуси (`partizany.by/search/?search=advanced&is_advanced=y&surname=...` — открытая база >244 тыс. партизан Беларуси, Украины, РФ и Польши с наградными листами и карточками)",
            "group": "ua",
            "era_min_birth": 1880,
            "era_max_birth": 1933,
        },

        # ---- Poland & Western Governorates (Latin/Polish Transliteration!) ----
        {
            "id": "geneteka",
            "source": f"Geneteka ({pol_surn})",
            "url": f"https://geneteka.genealodzy.pl/index.php?op=gt&lang=pol&bdm=B&w=00&rid=B&search_lastname={quote_plus(pol_surn)}",
            "regions": {"pl", "ua", "by_lt_md"},
            "agy_searchable": True,
            "agy_hint": "Geneteka (`geneteka.genealodzy.pl` — открытые индексы польских, галицийских, волынских, подольских, гродненских и виленских метрик; проверять ВСЕ польские и латинские варианты фамилии!)",
            "group": "pl",
        },
        {
            "id": "szukajwarchiwach",
            "source": f"Szukaj w Archiwach ({pol_surn})",
            "url": f"https://www.szukajwarchiwach.gov.pl/wyszukiwarka?q={quote_plus(pol_surn)}",
            "regions": {"pl", "ua", "by_lt_md"},
            "agy_searchable": False,
            "agy_hint": "",
            "tooltip_key": "tipSzukajVpn",
            "group": "pl",
        },
        {
            "id": "basia",
            "source": f"BaSIA ({pol_surn} · Великопольша)",
            "url": f"https://www.google.com/search?q={quote_plus('site:basia.famula.pl ' + pol_surn)}",
            "regions": {"pl"},
            "agy_searchable": True,
            "agy_hint": "BaSIA (`basia.famula.pl` — открытые индексы метрик Великопольши, Куявии и Поморья; проверять польские/немецкие варианты фамилии)",
            "group": "pl",
        },
        {
            "id": "jri_poland",
            "source": f"JRI-Poland ({pol_surn})",
            "url": f"https://www.google.com/search?q={quote_plus('site:jri-poland.org ' + pol_surn)}",
            "regions": {"pl", "jewish"},
            "agy_searchable": True,
            "agy_hint": "JRI-Poland (`jri-poland.org` — 5+ млн еврейских записей Польши и Галиции; проверять польские и немецко-идишские варианты фамилии)",
            "group": "pl",
        },

        {
            "id": "arolsen",
            "source": f"Arolsen Archives ({pol_surn})",
            "url": f"https://collections.arolsen-archives.org/en/search/?s={quote_plus(pol_surn)}",
            "regions": {"pl", "ua", "by_lt_md", "ru", "jewish"},
            "agy_searchable": True,
            "agy_hint": "Arolsen Archives (`collections.arolsen-archives.org/en/search/?s=...` — открытые карточки узников лагерей, остарбайтеров, перемещённых лиц и жертв нацизма 1939–1947; искать по латинским/польским/немецким вариантам фамилии)",
            "group": "ww2_eu",
            "era_min_birth": 1855,
            "era_max_birth": 1947,
        },
        {
            "id": "verlustlisten_ou",
            "source": f"Verlustlisten Ö-U 1.WK ({pol_surn})",
            "url": f"https://des.genealogy.net/ou1wk/search/index?lastname={quote_plus(pol_surn)}&search=Search",
            "regions": {"ua", "pl", "by_lt_md", "jewish"},
            "agy_searchable": True,
            "agy_hint": "Verlustlisten Österreich-Ungarn 1. WK (`des.genealogy.net/ou1wk/search/index?lastname=...&search=Search` — списки потерь Австро-Венгрии 1914–1919; открытый GET-поиск ТОЛЬКО латиницей в польской, немецкой и венгерской транскрипции фамилии, поддерживается маска `?`)",
            "group": "ww1_eu",
            "era_min_birth": 1860,
            "era_max_birth": 1903,
        },
        {
            "id": "icrc_ww1",
            "source": f"ICRC POWs 1914–1918 ({pol_surn})",
            "url": "https://grandeguerre.icrc.org/en/File/Search",
            "copy_text": pol_surn,
            "regions": {"ua", "pl", "by_lt_md", "ru", "jewish"},
            "agy_searchable": True,
            "agy_hint": "ICRC Prisoners of WWI (`grandeguerre.icrc.org/en/File/Search` — архив военнопленных и интернированных Красного Креста 1914–1918, картотеки Russian и Austro-Hungarian; интерактивная форма, искать латиницей в польской/немецкой/французской транскрипции и при необходимости давать пользователю точную картотеку и варианты написания)",
            "group": "ww1_eu",
            "era_min_birth": 1855,
            "era_max_birth": 1905,
        },
        # ---- Jewish Genealogy & Cemeteries ----
        {
            "id": "jewishgen",
            "source": f"JewishGen All ({pol_surn})",
            "url": "https://www.jewishgen.org/databases/all/",
            "copy_text": pol_surn,
            "regions": {"jewish", "ua", "pl", "by_lt_md"},
            "agy_searchable": False,
            "agy_hint": "JewishGen (`jewishgen.org/databases/all/` — базы Черты оседлости, ревизии, JOWBR; давать готовые ссылки и названия коллекций с латинскими вариантами фамилии)",
            "group": "jewish",
            "requires_jg": True,
        },
        {
            "id": "jewishgen_ua",
            "source": f"JewishGen Ukraine ({pol_surn})",
            "url": "https://www.jewishgen.org/databases/Ukraine/",
            "copy_text": pol_surn,
            "regions": {"jewish", "ua"},
            "agy_searchable": False,
            "agy_hint": "",
            "group": "jewish",
            "requires_jg": True,
        },
        {
            "id": "yadvashem",
            "source": "Yad Vashem (жертвы Шоа)",
            "url": "https://collections.yadvashem.org/ru/names",
            "copy_text": surn or pol_surn,
            "regions": {"jewish", "ua", "by_lt_md", "pl", "ru"},
            "agy_searchable": True,
            "agy_hint": "Yad Vashem (`collections.yadvashem.org/ru/names` / `site:collections.yadvashem.org` — Центральная база имён жертв Шоа и Листы свидетельских показаний; проверять через поиск и давать прямую ссылку для ручной проверки синонимов)",
            "group": "jewish",
            "era_min_birth": 1855,
            "era_max_birth": 1945,
        },
        {
            "id": "jewmil",
            "source": "Jewmil (еврейские воины / эвакуация)",
            "url": f"https://www.jewmil.com/search?q={quote_plus(full_q)}",
            "regions": {"jewish", "ru", "ua", "by_lt_md", "ca"},
            "agy_searchable": True,
            "agy_hint": "Jewmil (`jewmil.com` — еврейские воины и эвакуация)",
            "group": "jewish",
        },
        {
            "id": "mitzvatemet",
            "source": "Mitzvat Emet (евр. кладбища)",
            "url": "https://mitzvatemet.com/ru/burials",
            "regions": {"jewish", "ua", "by_lt_md", "ru", "ca"},
            "agy_searchable": False,
            "agy_hint": "Mitzvat Emet (`mitzvatemet.com/ru/burials` — фото и расшифровки еврейских надгробий в Украине, Беларуси, РФ, Казахстане, Литве; напрямую сайт закрыт от ботов, проверять дубликаты через JewishGen JOWBR и дать ссылку пользователю)",
            "group": "jewish",
        },
        {
            "id": "toldot",
            "source": "Toldot (евр. кладбища РФ/Укр)",
            "url": f"https://www.google.com/search?q={quote_plus('site:toldot.com/life/cemetery ' + surn)}",
            "regions": {"jewish", "ru", "ua"},
            "agy_searchable": True,
            "agy_hint": "Toldot (`toldot.com/life/cemetery` / `site:toldot.com/life/cemetery` — 100 000+ еврейских захоронений РФ и Украины)",
            "group": "jewish",
        },

        # ---- FamilySearch (Deep Prefilled Links: Latin + Cyrillic, ±5 years, anyPlace) ----
        {
            "id": "fs_index_lat",
            "source": f"FamilySearch ({pol_surn})",
            "url": (
                f"https://www.familysearch.org/search/record/results?q.givenName={quote_plus(lat_first)}&q.surname={quote_plus(pol_surn)}"
                + (f"&q.birthLikeDate.from={birth_year - 5}&q.birthLikeDate.to={birth_year + 5}" if birth_year else "")
                + (f"&q.anyPlace={quote_plus(lat_place)}" if lat_place else "")
            ),
            "regions": {"all"},
            "agy_searchable": False,
            "agy_hint": "FamilySearch (индексы и каталог плёнок — давать прямые ссылки и номера DGS)",
            "group": "core",
            "requires_fs": True,
        },
        *(
            [
                {
                    "id": "fs_index_cyr",
                    "source": f"FamilySearch ({surn})",
                    "url": (
                        f"https://www.familysearch.org/search/record/results?q.givenName={quote_plus(first)}&q.surname={quote_plus(surn)}"
                        + (f"&q.birthLikeDate.from={birth_year - 5}&q.birthLikeDate.to={birth_year + 5}" if birth_year else "")
                        + (f"&q.anyPlace={quote_plus(place_q)}" if place_q else "")
                    ),
                    "regions": {"all"},
                    "agy_searchable": False,
                    "agy_hint": "",
                    "group": "core",
                    "requires_fs": True,
                }
            ]
            if surn and _has_cyrillic(surn)
            else []
        ),
        {
            "id": "fs_catalog",
            "source": "FamilySearch (Catalog)",
            "url": (
                f"https://www.familysearch.org/search/catalog/results?count=20&query=%2Bplace%3A{quote_plus(place_q)}"
                if place_q
                else f"https://www.familysearch.org/search/catalog/results?count=20&query=%2Bsurname%3A{quote_plus(pol_surn)}"
            ),
            "regions": {"all"},
            "agy_searchable": False,
            "agy_hint": "",
            "group": "core",
            "requires_fs": True,
        },
        # ---- MyHeritage SuperSearch (prefilled name + Soundex + Global Name Translation) ----
        {
            "id": "myheritage",
            "source": f"MyHeritage ({surn or pol_surn})",
            "url": (
                "https://www.myheritage.com/research?action=query&formId=1&formMode=0&qname=Name"
                + (f"+fn.{quote_plus(first)}+fnmo.2+fnmsvos.1+fnmsmi.1" if first else "")
                + (f"+ln.{quote_plus(surn or pol_surn)}+lnmo.3+lnmsdm.1+lnmsmf3.1+lnmsrs.1" if (surn or pol_surn) else "")
            ),
            "regions": {"all"},
            "agy_searchable": False,
            "agy_hint": "",
            "group": "core",
            "requires_mh": True,
        },
                {
            "id": "fs_images",
            "source": "FamilySearch (Images)",
            "url": (
                f"https://www.familysearch.org/records/images/search-results?place={quote_plus(place_q)}"
                if place_q
                else "https://www.familysearch.org/records/images/"
            ),
            "regions": {"all"},
            "agy_searchable": False,
            "agy_hint": "",
            "group": "core",
            "requires_fs": True,
        },
    ]

    # Mark each DB as recommended (matched by geography) or extra (available under "Показать все базы")
    quick_links: List[Dict[str, Any]] = []
    agy_targets: List[str] = []

    for db in all_dbs:
        db_regs = db["regions"]
        if "all" in db_regs:
            matched = True
        elif geo["geo_unknown"]:
            # When no geographic location is specified, search across ALL available databases
            matched = True
        else:
            matched = bool(db_regs & active_regions)

        if db.get("requires_fs") and not has_familysearch_account:
            matched = False
        if db.get("requires_jg") and not has_jewishgen_account:
            matched = False
        if db.get("requires_mh") and not has_myheritage_account:
            matched = False

        if matched and birth_year is not None:
            emin = db.get("era_min_birth")
            emax = db.get("era_max_birth")
            if (emin is not None and birth_year < emin) or (emax is not None and birth_year > emax):
                matched = False

        quick_links.append({
            "id": db["id"],
            "source": db["source"],
            "url": db["url"],
            "copy_text": db.get("copy_text", ""),
            "tooltip_key": db.get("tooltip_key", ""),
            "matched": matched,
            "group": db["group"],
        })

        if matched and db["agy_hint"]:
            agy_targets.append(db["agy_hint"])

    # Sort quick_links in user-defined priority order:
    # 1) FamilySearch, 2) MyHeritage, 3) JewishGen (+ Jewish), 4) Ukrainian, 5) Polish & Arolsen, 6) Russian
    db_order = {
        "fs_index_lat": 10,
        "fs_index_cyr": 11,
        "fs_catalog": 12,
        "fs_images": 13,
        "myheritage": 20,
        "jewishgen": 30,
        "jewishgen_ua": 31,
        "yadvashem": 32,
        "mitzvatemet": 33,
        "jewmil": 34,
        "toldot": 35,
        "pra_in_ua": 40,
        "ridni_catalog": 41,
        "uaroots": 42,
        "archival_name": 43,
        "zhnivo_by": 44,
        "partizany_by": 45,
        "google_archive": 46,
        "geneteka": 50,
        "szukajwarchiwach": 51,
        "basia": 52,
        "jri_poland": 53,
        "arolsen": 54,
        "verlustlisten_ou": 55,
        "icrc_ww1": 56,
        "yandex_archive": 60,
        "vgd": 61,
        "familio": 62,
        "pamyat_naroda": 63,
        "gwar": 64,
        "ria1914": 65,
        "openlist": 66,
        "velikie_opisi": 66,
        "nashi_predki": 67,
        "svrt": 68,
        "duhovenstvo": 69,
        "inkeri_rep": 70,
    }
    quick_links.sort(key=lambda item: db_order.get(item["id"], 99))

    return {
        "geo": geo,
        "variants": variants_info,
        "quick_links": quick_links,
        "agy_targets": agy_targets,
    }
