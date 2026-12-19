"""Direct, dependency-free GEDCOM parser tailored for MyHeritage exports."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple


CURRENT_YEAR = datetime.now().year
YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20[0-2]\d)\b")


@dataclass
class ParsedPerson:
    xref: str
    full_name: str
    given_name: str
    surname: str
    maiden_surname: str
    sex: str
    birth_date: str
    birth_year: Optional[int]
    birth_place: str
    death_date: str
    death_year: Optional[int]
    death_place: str
    burial_place: str
    occupation: str
    notes: str
    is_living: bool
    famc: List[str] = field(default_factory=list)
    fams: List[str] = field(default_factory=list)
    father_xref: Optional[str] = None
    mother_xref: Optional[str] = None
    media: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class ParsedFamily:
    xref: str
    husb_xref: Optional[str] = None
    wife_xref: Optional[str] = None
    marr_date: str = ""
    marr_place: str = ""
    children: List[str] = field(default_factory=list)


def _decode_gedcom_bytes(raw: bytes) -> str:
    """Decode GEDCOM respecting 1 CHAR header so malformed bytes never cause UTF-8 -> CP1251 mojibake."""
    head = raw[:4096]
    if raw.startswith(b"\xef\xbb\xbf") or b"CHAR UTF-8" in head.upper() or b"CHAR UTF8" in head.upper():
        return raw.decode("utf-8-sig", errors="replace")
    if b"CHAR ANSI" in head.upper() or b"CHAR WINDOWS-1251" in head.upper() or b"CHAR CP1251" in head.upper():
        return raw.decode("cp1251", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # If mostly valid UTF-8 (e.g., few bad bytes), still prefer UTF-8 over CP1251 mojibake
        utf8_try = raw.decode("utf-8-sig", errors="replace")
        if utf8_try.count("\ufffd") <= max(5, len(raw) // 10000):
            return utf8_try
        return raw.decode("cp1251", errors="replace")


def _extract_year(date_str: str) -> Optional[int]:
    if not date_str:
        return None
    m = YEAR_RE.search(date_str)
    return int(m.group(1)) if m else None


def _clean_name_parts(raw_name: str) -> Tuple[str, str, str]:
    """Parse GEDCOM NAME like 'Галина Васильевна /Щипанова (Чинёнова)/'."""
    raw_name = re.sub(r"\s+", " ", raw_name).strip()
    m = re.search(r"/([^/]*)/", raw_name)
    surname = m.group(1).strip() if m else ""
    given = re.sub(r"/[^/]*/", "", raw_name).strip()
    given = re.sub(r"\s+", " ", given)
    full = f"{given} {surname}".strip() if surname else given
    if not full:
        full = "(без имени)"
    return full, given, surname


def _parse_gedcom_records(text: str) -> List[Tuple[int, Optional[str], str, str]]:
    """Return flat list of (level, xref, tag, value) with CONT/CONC already merged."""
    lines: List[Tuple[int, Optional[str], str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^(\d+)\s+(?:(@[^@]+@)\s+)?([A-Za-z0-9_]+)(?:\s+(.*))?$", line)
        if not m:
            continue
        level = int(m.group(1))
        xref = m.group(2)
        tag = m.group(3).upper()
        val = m.group(4) or ""
        if tag in ("CONT", "CONC") and lines:
            prev_lvl, prev_xref, prev_tag, prev_val = lines[-1]
            sep = "\n" if tag == "CONT" else ""
            lines[-1] = (prev_lvl, prev_xref, prev_tag, f"{prev_val}{sep}{val}")
        else:
            lines.append((level, xref, tag, val))
    return lines


def parse_gedcom_bytes(raw: bytes) -> Tuple[List[ParsedPerson], List[ParsedFamily]]:
    text = _decode_gedcom_bytes(raw)
    rows = _parse_gedcom_records(text)

    note_records: Dict[str, str] = {}
    obje_records: Dict[str, Dict[str, str]] = {}
    indi_blocks: List[Tuple[str, List[Tuple[int, str, str]]]] = []
    fam_blocks: List[Tuple[str, List[Tuple[int, str, str]]]] = []

    current_type: Optional[str] = None
    current_xref: Optional[str] = None
    current_sub: List[Tuple[int, str, str]] = []

    def flush():
        nonlocal current_type, current_xref, current_sub
        if not current_type or not current_xref:
            return
        if current_type == "INDI":
            indi_blocks.append((current_xref, current_sub))
        elif current_type == "FAM":
            fam_blocks.append((current_xref, current_sub))
        current_type = None
        current_xref = None
        current_sub = []

    for lvl, xref, tag, val in rows:
        if lvl == 0:
            flush()
            if tag == "NOTE" and xref:
                note_records[xref] = val
                current_type = "NOTE"
                current_xref = xref
            elif tag == "OBJE" and xref:
                obje_records[xref] = {"file": "", "title": "", "form": "", "is_primary": "", "event": ""}
                current_type = "OBJE"
                current_xref = xref
                current_sub = []
            elif tag in ("INDI", "FAM") and xref:
                current_type = tag
                current_xref = xref
                current_sub = []
            else:
                current_type = None
                current_xref = None
        else:
            if current_type == "NOTE" and current_xref:
                if val:
                    note_records[current_xref] = (
                        note_records.get(current_xref, "") + "\n" + val
                    ).strip()
            elif current_type == "OBJE" and current_xref:
                rec = obje_records[current_xref]
                v = val.strip()
                if tag == "FILE" and v and not rec["file"]:
                    rec["file"] = v
                elif tag == "TITL" and v and not rec["title"]:
                    rec["title"] = v
                elif tag == "FORM" and v and not rec["form"]:
                    rec["form"] = v
                elif tag == "_PRIM" and v.upper() == "Y":
                    rec["is_primary"] = "1"
            elif current_type in ("INDI", "FAM"):
                current_sub.append((lvl, tag, val))
    flush()

    families: Dict[str, ParsedFamily] = {}
    for xref, sub in fam_blocks:
        fam = ParsedFamily(xref=xref)
        ctx = ""
        for lvl, tag, val in sub:
            if lvl == 1:
                ctx = tag
                if tag == "HUSB":
                    fam.husb_xref = val.strip()
                elif tag == "WIFE":
                    fam.wife_xref = val.strip()
                elif tag == "CHIL":
                    fam.children.append(val.strip())
            elif lvl == 2 and ctx == "MARR":
                if tag == "DATE":
                    fam.marr_date = val.strip()
                elif tag == "PLAC":
                    fam.marr_place = val.strip()
        families[xref] = fam

    persons: Dict[str, ParsedPerson] = {}
    for xref, sub in indi_blocks:
        names: List[str] = []
        given_explicit = ""
        surn_explicit = ""
        marnm_explicit = ""
        sex = ""
        birth_date = ""
        birth_place = ""
        death_date = ""
        death_place = ""
        burial_place = ""
        has_death_or_burial = False
        occupations: List[str] = []
        notes: List[str] = []
        famc: List[str] = []
        fams: List[str] = []
        media_items: List[Dict[str, str]] = []
        cur_obje: Optional[Dict[str, str]] = None
        cur_obje_lvl: int = 0

        ctx = ""
        for lvl, tag, val in sub:
            if cur_obje is not None and lvl <= cur_obje_lvl:
                if cur_obje.get("file"):
                    media_items.append(cur_obje)
                cur_obje = None
                cur_obje_lvl = 0

            if cur_obje is not None and lvl > cur_obje_lvl:
                v = val.strip()
                if tag == "FILE" and v and not cur_obje["file"]:
                    cur_obje["file"] = v
                elif tag == "TITL" and v and not cur_obje["title"]:
                    cur_obje["title"] = v
                elif tag == "FORM" and v and not cur_obje["form"]:
                    cur_obje["form"] = v
                elif tag == "_PRIM" and v.upper() == "Y":
                    cur_obje["is_primary"] = "1"
                continue

            if lvl == 1:
                ctx = tag
                if tag == "OBJE":
                    v = val.strip()
                    if v.startswith("@") and v.endswith("@") and v in obje_records:
                        media_items.append(dict(obje_records[v]))
                    else:
                        cur_obje = {"file": "", "title": "", "form": "", "is_primary": "", "event": ""}
                        cur_obje_lvl = 1
                    continue
                if tag == "NAME":
                    names.append(val)
                elif tag == "SEX":
                    sex = val.strip().upper()[:1]
                elif tag == "DEAT":
                    has_death_or_burial = True
                elif tag == "BURI":
                    has_death_or_burial = True
                elif tag == "OCCU" and val.strip():
                    occupations.append(val.strip())
                elif tag == "NOTE":
                    v = val.strip()
                    if v.startswith("@") and v.endswith("@") and v in note_records:
                        notes.append(note_records[v])
                    elif v:
                        notes.append(v)
                elif tag == "FAMC":
                    famc.append(val.strip())
                elif tag == "FAMS":
                    fams.append(val.strip())
            elif lvl == 2:
                v = val.strip()
                if tag == "OBJE":
                    if v.startswith("@") and v.endswith("@") and v in obje_records:
                        mcopy = dict(obje_records[v])
                        mcopy["event"] = ctx
                        media_items.append(mcopy)
                    else:
                        cur_obje = {"file": "", "title": "", "form": "", "is_primary": "", "event": ctx}
                        cur_obje_lvl = 2
                    continue
                if ctx == "NAME":
                    if tag == "GIVN" and not given_explicit:
                        given_explicit = v
                    elif tag == "SURN" and not surn_explicit:
                        surn_explicit = v
                    elif tag == "_MARNM" and not marnm_explicit:
                        marnm_explicit = v
                elif ctx == "BIRT":
                    if tag == "DATE" and not birth_date:
                        birth_date = v
                    elif tag == "PLAC" and not birth_place:
                        birth_place = v
                elif ctx == "DEAT":
                    if tag == "DATE" and not death_date:
                        death_date = v
                    elif tag == "PLAC" and not death_place:
                        death_place = v
                elif ctx == "BURI":
                    if tag == "PLAC" and not burial_place:
                        burial_place = v
                elif ctx == "OCCU" and tag == "PLAC" and v and occupations:
                    occupations[-1] = f"{occupations[-1]} ({v})"


        if cur_obje is not None and cur_obje.get("file"):
            media_items.append(cur_obje)
        # Deduplicate media by file path/URL
        uniq_media: List[Dict[str, str]] = []
        seen_files = set()
        for mi in media_items:
            f = (mi.get("file") or "").strip()
            if f and f not in seen_files:
                seen_files.add(f)
                uniq_media.append(mi)

        primary_raw_name = names[0] if names else ""
        full_name, parsed_given, parsed_surn = _clean_name_parts(primary_raw_name)
        given = given_explicit or parsed_given
        surname = surn_explicit or parsed_surn
        maiden = surname
        if marnm_explicit and marnm_explicit.lower() != surname.lower():
            full_name = f"{given} {marnm_explicit} ({surname})".strip() if surname else f"{given} {marnm_explicit}".strip()
            surname = marnm_explicit

        birth_year = _extract_year(birth_date)
        death_year = _extract_year(death_date)

        if has_death_or_burial or death_year is not None or death_place or burial_place:
            is_living = False
        elif birth_year is not None:
            is_living = birth_year > (CURRENT_YEAR - 105)
        else:
            is_living = True

        persons[xref] = ParsedPerson(
            xref=xref,
            full_name=full_name,
            given_name=given,
            surname=surname,
            maiden_surname=maiden,
            sex=sex,
            birth_date=birth_date,
            birth_year=birth_year,
            birth_place=birth_place,
            death_date=death_date,
            death_year=death_year,
            death_place=death_place,
            burial_place=burial_place,
            occupation="; ".join(occupations),
            notes="\n\n".join(n for n in notes if n),
            is_living=is_living,
            famc=famc,
            fams=fams,
            media=uniq_media,
        )

    for fam in families.values():
        for child_xref in fam.children:
            child = persons.get(child_xref)
            if child:
                if fam.husb_xref and not child.father_xref:
                    child.father_xref = fam.husb_xref
                if fam.wife_xref and not child.mother_xref:
                    child.mother_xref = fam.wife_xref

    for fam in families.values():
        earliest_child = None
        for child_xref in fam.children:
            c = persons.get(child_xref)
            if c and c.birth_year:
                if earliest_child is None or c.birth_year < earliest_child:
                    earliest_child = c.birth_year
        if earliest_child is not None and earliest_child <= (CURRENT_YEAR - 85):
            for p_xref in (fam.husb_xref, fam.wife_xref):
                p = persons.get(p_xref) if p_xref else None
                if p and p.birth_year is None and p.death_year is None:
                    p.is_living = False

    return list(persons.values()), list(families.values())


def parse_gedcom_file(path: Path) -> Tuple[List[ParsedPerson], List[ParsedFamily]]:
    return parse_gedcom_bytes(path.read_bytes())


def generate_name_variants(surname: str, maiden_surname: str = "") -> List[str]:
    """Generate practical ex-USSR archival spelling variants (е/ё, unstressed vowels, endings)."""
    bases = []
    for raw in (surname, maiden_surname):
        for token in re.split(r"[\s(),/]+", raw or ""):
            token = token.strip()
            if len(token) >= 2 and token not in bases:
                bases.append(token)

    variants: List[str] = []

    def add(v: str):
        v = v.strip()
        if v and v not in variants:
            variants.append(v)

    for base in bases:
        add(base)
        if "ё" in base.lower():
            add(base.replace("ё", "е").replace("Ё", "Е"))
        if "е" in base.lower():
            idx = base.lower().find("е")
            if idx >= 1:
                add(base[:idx] + ("Ё" if base[idx].isupper() else "ё") + base[idx + 1 :])
                add(base[:idx] + ("И" if base[idx].isupper() else "и") + base[idx + 1 :])
        if "и" in base.lower():
            idx = base.lower().find("и")
            if idx >= 1:
                add(base[:idx] + ("Е" if base[idx].isupper() else "е") + base[idx + 1 :])
        low = base.lower()
        if low.endswith("ова") or low.endswith("ева") or low.endswith("ёва") or low.endswith("ина"):
            add(base[:-1])
        elif low.endswith("ская"):
            add(base[:-2] + "ий")
        elif low.endswith("цкая"):
            add(base[:-2] + "ий")
        elif low.endswith("ев"):
            add(base[:-2] + "ёв")
            add(base[:-2] + "ов")
        elif low.endswith("ов"):
            add(base[:-2] + "ев")

    return variants[:12]


def build_quick_search_links(
    given_name: str,
    surname: str,
    maiden_surname: str = "",
    birth_year: Optional[int] = None,
    birth_place: str = "",
) -> List[Dict[str, str]]:
    """Build ready-to-click research URLs for major ex-USSR genealogical databases."""
    from urllib.parse import quote_plus

    surn = (maiden_surname or surname or "").strip()
    parts = [p for p in (given_name or "").split() if p]
    first = parts[0] if parts else ""
    patr = parts[1] if len(parts) > 1 else ""
    full_q = " ".join(x for x in (surn, first, patr) if x).strip()
    year_q = str(birth_year) if birth_year else ""

    return [
        {
            "source": "Память народа (ВОВ 1941–1945)",
            "url": f"https://pamyat-naroda.ru/heroes/?last_name={quote_plus(surn)}&first_name={quote_plus(first)}&middle_name={quote_plus(patr)}&date_birth={quote_plus(year_q)}",
        },
        {
            "source": "ГВАР (Первая мировая 1914–1918)",
            "url": f"https://gwar.mil.ru/heroes/?last_name={quote_plus(surn)}&first_name={quote_plus(first)}&middle_name={quote_plus(patr)}",
        },
        {
            "source": "Открытый список (репрессии)",
            "url": f"https://ru.openlist.wiki/index.php?search={quote_plus(full_q)}",
        },
        {
            "source": "Jewmil (еврейские воины / эвакуация)",
            "url": f"https://www.jewmil.com/search?q={quote_plus(full_q)}",
        },
        {
            "source": "Google / Архивный поиск",
            "url": f"https://www.google.com/search?q={quote_plus(full_q + (' ' + year_q if year_q else '') + (' ' + birth_place if birth_place else ''))}",
        },
        {
            "source": "FamilySearch (индексы)",
            "url": (
                f"https://www.familysearch.org/search/record/results?q.givenName={quote_plus(first)}&q.surname={quote_plus(surn)}"
                + (f"&q.birthLikeDate.from={birth_year - 3}&q.birthLikeDate.to={birth_year + 3}" if birth_year else "")
                + (f"&q.birthLikePlace={quote_plus(birth_place)}" if birth_place else "")
            ),
        },
        {
            "source": "FamilySearch (каталог плёнок)",
            "url": (
                f"https://www.familysearch.org/search/catalog/results?count=20&query=%2Bplace%3A{quote_plus(birth_place)}"
                if birth_place
                else f"https://www.familysearch.org/search/catalog/results?count=20&query=%2Bsurname%3A{quote_plus(surn)}"
            ),
        },
        {
            "source": "FamilySearch (снимки Images)",
            "url": (
                f"https://www.familysearch.org/records/images/search-results?place={quote_plus(birth_place)}"
                if birth_place
                else "https://www.familysearch.org/records/images/"
            ),
        },
        {
            "source": "Яндекс Архивы",
            "url": f"https://yandex.ru/archive/search?text={quote_plus(full_q + (' ' + year_q if year_q else '') + (' ' + birth_place if birth_place else ''))}",
        },
        {
            "source": "JewishGen (еврейские базы)",
            "url": f"https://www.jewishgen.org/databases/all/?surname={quote_plus(surn)}",
        },
    ]
