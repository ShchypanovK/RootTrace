"""Archive inquiry draft generator, HTML case report, and GEDCOM export."""

from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from storage import get_person_detail, get_tree_dir


def generate_archive_letter(tree_id: str, person_xref: str, archive_name: str = "Державний архів") -> str:
    from storage import load_config
    lang = load_config().get("language", "uk")
    detail = get_person_detail(tree_id, person_xref)
    p = detail["person"]
    variants = ", ".join(detail["name_variants"]) or p["surname"] or ""
    father_name = detail["father"]["full_name"] if detail["father"] else "неизвестно"
    mother_name = detail["mother"]["full_name"] if detail["mother"] else "неизвестно"

    spouses_str = "; ".join(
        f"{s['full_name']} (брак: {s.get('marr_date') or '?'}, {s.get('marr_place') or '?'})"
        for s in detail["spouses"]
        if not s.get("is_living")
    )
    children_str = "; ".join(
        f"{c['full_name']} ({c.get('birth_date') or '?'})"
        for c in detail["children"]
        if not c.get("is_living")
    )

    if lang == "en":
        letter = f"""Subject: Genealogical Inquiry: {p['full_name']} ({p['birth_date'] or 'birth year approximate'})

Dear {archive_name} Staff,

I kindly request your assistance in locating archival records concerning my ancestor — {p['full_name']} (possible surname spellings: {variants}).

Known details:
- Birth date & place: {p['birth_date'] or 'unknown'} / {p['birth_place'] or 'birth place unknown (main research goal)'}.
- Death date & place: {p['death_date'] or 'unknown'} / {p['death_place'] or '—'}.
- Parents: father — {father_name}, mother — {mother_name}.
- Spouse(s): {spouses_str or 'not specified'}.
- Children (historical): {children_str or 'not specified'}.
- Occupation / notes: {p['occupation'] or '—'}. {p['notes'] or ''}

Could you please advise whether your archive holds relevant records (parish registers, civil registry acts, household books, personal files, or census lists) mentioning this person, particularly their exact birthplace and parents?

If these holdings were transferred elsewhere, I would appreciate guidance on where to inquire. Please inform me of the research conditions, required documents, turnaround time, fees, and payment methods before proceeding with any paid work.

Sincerely,
[Your Full Name]
[City / Country]
[Your E-mail & Phone]
"""
    else:
        letter = f"""Тема: Генеалогічний запит: {p['full_name']} ({p['birth_date'] or 'рік нар. уточнюється'})

Шановні співробітники {archive_name}!

Прошу надати сприяння у пошуку архівних відомостей про мого предка — {p['full_name']} (можливі варіанти написання прізвища: {variants}).

Відомі відомості:
- Дата і місце народження: {p['birth_date'] or 'невідомо'} / {p['birth_place'] or 'місце народження невідоме (головна мета пошуку)'}.
- Дата і місце смерті: {p['death_date'] or 'невідомо'} / {p['death_place'] or '—'}.
- Батьки: батько — {father_name}, мати — {mother_name}.
- Подружжя: {spouses_str or 'не вказано'}.
- Діти (історичні): {children_str or 'не вказано'}.
- Рід занять / нотатки (сімейні відомості): {p['occupation'] or '—'}. {p['notes'] or ''}

Прошу повідомити, чи зберігаються у вашому архіві документи (метричні книги, актові записи РАЦС, домові/погосподарські книги, особові справи чи ревізькі казки), що містять відомості про зазначену особу, зокрема точне місце народження та відомості про батьків.

Якщо фонди передано до іншого архіву, буду вдячний за підказку, куди варто звернутися. Прошу повідомити умови виконання запиту, перелік необхідних документів, терміни, вартість та способи оплати. Прошу розпочинати платні роботи лише після окремого погодження вартості.

З повагою,
[Ваше ПІБ]
[Місто / країна проживання]
[Ваш e-mail і телефон]
"""
    return letter.strip()


def generate_case_html_report(tree_id: str, person_xref: str) -> str:
    detail = get_person_detail(tree_id, person_xref)
    p = detail["person"]
    esc = html.escape

    artifacts_html = "".join(
        f"""
        <tr>
            <td><strong>{esc(a['title'])}</strong></td>
            <td>{esc(a['artifact_type'])}</td>
            <td><span class="badge">{esc(a['status'])}</span></td>
            <td>{f'<a href="{esc(a["source_url"])}" target="_blank">Открыть</a>' if a.get("source_url") else esc(a.get("file_rel_path") or "—")}</td>
            <td>{esc(a.get('notes') or '')}</td>
        </tr>
        """
        for a in detail["artifacts"]
    ) or '<tr><td colspan="5">Артефакты пока не добавлены.</td></tr>'

    logs_html = "".join(
        f"""
        <tr>
            <td>{esc(s['checked_at'])}</td>
            <td>{esc(s['source_name'])}</td>
            <td>{esc(s['query_text'] or '')}</td>
            <td>{esc(s['outcome'])}</td>
            <td>{esc(s['notes'] or '')}</td>
        </tr>
        """
        for s in detail["search_logs"]
    ) or '<tr><td colspan="5">Журнал поисков пуст.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Отчёт по делу: {esc(p['full_name'])}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 960px; margin: 32px auto; padding: 0 20px; color: #1e293b; line-height: 1.55; }}
  h1 {{ margin-bottom: 4px; color: #0f172a; }}
  .meta {{ color: #64748b; font-size: 14px; margin-bottom: 24px; }}
  .card {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px 20px; margin-bottom: 20px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: #e0f2fe; color: #0369a1; font-size: 12px; font-weight: 600; }}
</style>
</head>
<body>
  <h1>{esc(p['full_name'])}</h1>
  <div class="meta">ID: {esc(p['xref'])} · Сформировано в RootTrace {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

  <div class="card">
    <h2>Основные сведения из GEDCOM</h2>
    <p><strong>Рождение:</strong> {esc(p['birth_date'] or 'неизвестно')} — {esc(p['birth_place'] or 'место неизвестно')}</p>
    <p><strong>Смерть:</strong> {esc(p['death_date'] or 'неизвестно')} — {esc(p['death_place'] or '—')}</p>
    <p><strong>Варианты фамилии:</strong> {esc(', '.join(detail['name_variants']) or '—')}</p>
    <p><strong>Заметки:</strong> {esc(p['notes'] or '—')}</p>
  </div>

  <h2>Найденные артефакты и документы</h2>
  <table>
    <thead><tr><th>Название</th><th>Тип</th><th>Статус</th><th>Ссылка / файл</th><th>Заметки</th></tr></thead>
    <tbody>{artifacts_html}</tbody>
  </table>

  <h2>Журнал проверенных источников</h2>
  <table>
    <thead><tr><th>Дата</th><th>Источник</th><th>Запрос</th><th>Итог</th><th>Заметки</th></tr></thead>
    <tbody>{logs_html}</tbody>
  </table>
</body>
</html>
"""


def export_tree_gedcom_with_notes(tree_id: str) -> str:
    """Export the tree's original GEDCOM enriched with saved RootTrace artifact notes."""
    import sqlite3

    tdir = get_tree_dir(tree_id)
    raw_ged = (tdir / "source.ged").read_text(encoding="utf-8-sig", errors="replace")

    conn = sqlite3.connect(str(tdir / "tree.sqlite"))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM artifacts ORDER BY created_at ASC").fetchall()
    finally:
        conn.close()

    by_person: Dict[str, list] = {}
    for r in rows:
        by_person.setdefault(r["person_xref"], []).append(dict(r))

    if not by_person:
        return raw_ged

    out_lines = []
    current_indi = None
    for line in raw_ged.splitlines():
        stripped = line.strip()
        if stripped.startswith("0 ") and stripped.endswith(" INDI"):
            parts = stripped.split()
            current_indi = parts[1] if len(parts) >= 3 else None
            out_lines.append(line)
            if current_indi and current_indi in by_person:
                for art in by_person[current_indi]:
                    note_body = f"[RootTrace | {art['status']}] {art['title']}"
                    if art.get("source_url"):
                        note_body += f" ({art['source_url']})"
                    if art.get("notes"):
                        note_body += f" — {art['notes']}"
                    clean_note = note_body.replace("\r", " ").replace("\n", " ")
                    out_lines.append(f"1 NOTE {clean_note}")
        else:
            out_lines.append(line)

    return "\n".join(out_lines) + "\n"


def text_to_docx_bytes(title: str, body_text: str) -> bytes:
    """Build a clean, valid Microsoft Word (.docx) file in memory with zero external dependencies."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    def _p_xml(text: str, bold: bool = False, size_half_pt: int = 22, space_after: int = 120) -> str:
        t = escape(text)
        b_tag = "<w:b/>" if bold else ""
        return (
            f'<w:p><w:pPr><w:spacing w:after="{space_after}" w:line="276" w:lineRule="auto"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
            f'{b_tag}<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/></w:rPr>'
            f'<w:t xml:space="preserve">{t}</w:t></w:r></w:p>'
        )

    paragraphs = []
    clean_lines = (body_text or "").replace("\r\n", "\n").split("\n")
    has_heading = any(ln.strip().startswith("#") for ln in clean_lines[:3])
    if title and not has_heading:
        paragraphs.append(_p_xml(title.strip(), bold=True, size_half_pt=28, space_after=180))

    for raw in clean_lines:
        s = raw.strip()
        if not s:
            paragraphs.append(_p_xml("", bold=False, size_half_pt=22, space_after=60))
            continue
        if s.startswith("### "):
            paragraphs.append(_p_xml(s[4:].strip(), bold=True, size_half_pt=24, space_after=100))
        elif s.startswith("## "):
            paragraphs.append(_p_xml(s[3:].strip(), bold=True, size_half_pt=26, space_after=120))
        elif s.startswith("# "):
            paragraphs.append(_p_xml(s[2:].strip(), bold=True, size_half_pt=28, space_after=160))
        else:
            # Strip simple markdown bold markers **text** for clean Word output
            clean = s.replace("**", "")
            is_bold = clean.startswith("Тема:") or clean.startswith("Кому:") or clean.startswith("От кого:")
            paragraphs.append(_p_xml(clean, bold=is_bold, size_half_pt=22, space_after=100))

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1417"/></w:sectPr>'
        '</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", rels.encode("utf-8"))
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()


def html_to_docx_bytes(title: str, html_content: str) -> bytes:
    """Convert an HTML report into a structured Word (.docx) with headings, lists, and real tables."""
    import io
    import zipfile
    from html.parser import HTMLParser
    from xml.sax.saxutils import escape

    class _DocParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.blocks = []  # ("h1"|"h2"|"h3"|"p"|"li", text) or ("table", [[(is_hdr, text), ...], ...])
            self._skip = 0
            self._cur_tag = ""
            self._buf = []
            self._in_table = False
            self._cur_table = []
            self._cur_row = []
            self._in_cell = False
            self._cell_is_hdr = False
            self._cell_buf = []

        def _flush_text(self) -> None:
            txt = " ".join("".join(self._buf).split()).strip()
            if txt and txt.lower() not in ("перейти к отчёту", "перейти к отчету"):
                self.blocks.append((self._cur_tag or "p", txt))
            self._buf = []
            self._cur_tag = ""

        def handle_starttag(self, tag, attrs):
            t = tag.lower()
            if t in ("style", "script", "head", "nav", "svg"):
                self._skip += 1
                return
            if self._skip:
                return
            if t == "table":
                self._flush_text()
                self._in_table = True
                self._cur_table = []
            elif t == "tr" and self._in_table:
                self._cur_row = []
            elif t in ("td", "th") and self._in_table:
                self._in_cell = True
                self._cell_is_hdr = (t == "th")
                self._cell_buf = []
            elif not self._in_table and t in ("h1", "h2", "h3", "h4", "p", "li"):
                self._flush_text()
                self._cur_tag = "h3" if t == "h4" else t
            elif t == "br":
                if self._in_cell:
                    self._cell_buf.append(" ")
                else:
                    self._buf.append(" ")

        def handle_endtag(self, tag):
            t = tag.lower()
            if t in ("style", "script", "head", "nav", "svg"):
                self._skip = max(0, self._skip - 1)
                return
            if self._skip:
                return
            if t in ("td", "th") and self._in_cell:
                txt = " ".join("".join(self._cell_buf).split()).strip()
                self._cur_row.append((self._cell_is_hdr, txt))
                self._in_cell = False
                self._cell_buf = []
            elif t == "tr" and self._in_table:
                if self._cur_row:
                    self._cur_table.append(self._cur_row)
                self._cur_row = []
            elif t == "table" and self._in_table:
                if self._cur_table:
                    self.blocks.append(("table", self._cur_table))
                self._in_table = False
                self._cur_table = []
            elif not self._in_table and t in ("h1", "h2", "h3", "h4", "p", "li"):
                self._flush_text()

        def handle_data(self, data):
            if self._skip:
                return
            if self._in_cell:
                self._cell_buf.append(data)
            else:
                self._buf.append(data)

    parser = _DocParser()
    parser.feed(html_content or "")
    parser._flush_text()

    if not parser.blocks:
        return text_to_docx_bytes(title, html_content)

    def _p_xml(text: str, bold: bool = False, size_half_pt: int = 22, space_after: int = 100, color: str = "2C241B") -> str:
        t = escape(text)
        b_tag = "<w:b/>" if bold else ""
        return (
            f'<w:p><w:pPr><w:spacing w:after="{space_after}" w:line="260" w:lineRule="auto"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
            f'{b_tag}<w:color w:val="{color}"/><w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/></w:rPr>'
            f'<w:t xml:space="preserve">{t}</w:t></w:r></w:p>'
        )

    def _tbl_xml(rows) -> str:
        max_cols = max((len(r) for r in rows), default=1)
        col_w = max(1200, int(9200 / max(1, max_cols)))
        tr_parts = []
        for r_idx, row in enumerate(rows):
            tc_parts = []
            for is_hdr, cell_txt in row:
                fill = ' w:fill="EFE7D8"' if (is_hdr or r_idx == 0) else ""
                shd = f'<w:shd w:val="clear" w:color="auto"{fill}/>' if fill else ""
                cell_p = _p_xml(cell_txt, bold=(is_hdr or r_idx == 0), size_half_pt=20, space_after=40)
                tc_parts.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{col_w}" w:type="dxa"/>{shd}'
                    f'<w:tcMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/>'
                    f'<w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tcMar>'
                    f'</w:tcPr>{cell_p}</w:tc>'
                )
            tr_parts.append("<w:tr>" + "".join(tc_parts) + "</w:tr>")
        borders = (
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="4" w:space="0" w:color="C8B89D"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="C8B89D"/>'
            '<w:left w:val="single" w:sz="4" w:space="0" w:color="C8B89D"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="C8B89D"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="DCD0BC"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="DCD0BC"/>'
            '</w:tblBorders>'
        )
        return (
            '<w:tbl><w:tblPr><w:tblW w:w="9200" w:type="dxa"/>' + borders + '</w:tblPr>'
            + "".join(tr_parts)
            + '</w:tbl>'
            + _p_xml("", size_half_pt=12, space_after=60)
        )

    body_parts = []
    if title and not any(b[0] == "h1" for b in parser.blocks[:2]):
        body_parts.append(_p_xml(title.strip(), bold=True, size_half_pt=30, space_after=180, color="5C3A1B"))

    for kind, val in parser.blocks:
        if kind == "h1":
            body_parts.append(_p_xml(val, bold=True, size_half_pt=30, space_after=160, color="5C3A1B"))
        elif kind == "h2":
            body_parts.append(_p_xml(val, bold=True, size_half_pt=26, space_after=120, color="6F451E"))
        elif kind == "h3":
            body_parts.append(_p_xml(val, bold=True, size_half_pt=24, space_after=90, color="4A3219"))
        elif kind == "li":
            body_parts.append(_p_xml(f"• {val}", bold=False, size_half_pt=21, space_after=60))
        elif kind == "table":
            body_parts.append(_tbl_xml(val))
        else:
            body_parts.append(_p_xml(val, bold=False, size_half_pt=21, space_after=90))

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        + "".join(body_parts)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1200"/></w:sectPr>'
        '</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", rels.encode("utf-8"))
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()


def _find_headless_browser() -> Optional[str]:
    """Locate Microsoft Edge or Google Chrome for crisp UTF-8 HTML -> PDF rendering without extra pip deps."""
    import os
    import platform
    import shutil

    candidates: List[str] = []
    if platform.system() == "Windows":
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            str(Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
            str(Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
            str(Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe") if local_app else "",
            str(Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe") if local_app else "",
            str(Path(pf) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"),
        ])
        for cmd in ("msedge", "chrome", "brave"):
            found = shutil.which(cmd)
            if found:
                candidates.append(found)
    else:
        for cmd in (
            "google-chrome",
            "chromium",
            "chromium-browser",
            "microsoft-edge",
            "msedge",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ):
            found = shutil.which(cmd) if not cmd.startswith("/") else (cmd if Path(cmd).is_file() else None)
            if found:
                candidates.append(found)

    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    return None


def html_to_pdf_file(
    title: str,
    html_text: str,
    out_pdf_path: Path,
    fallback_plain: str = "",
) -> bool:
    """Render an HTML report (or plain text fallback) to a PDF file using local Edge/Chrome headless."""
    import platform
    import subprocess
    import tempfile

    browser = _find_headless_browser()
    if not browser:
        return False

    print_css = (
        "<style>"
        "@page { size: A4; margin: 14mm; } "
        "body { -webkit-print-color-adjust: exact; print-color-adjust: exact; } "
        "a { word-break: break-word; } "
        "table { page-break-inside: auto; } tr { page-break-inside: avoid; }"
        "</style>"
    )
    src = (html_text or "").strip()
    if src:
        if "</head>" in src.lower():
            src = re.sub(r"</head>", print_css + "</head>", src, count=1, flags=re.IGNORECASE)
        else:
            src = f"<!DOCTYPE html><html lang=\"uk\"><head><meta charset=\"UTF-8\"><title>{html.escape(title or 'Report')}</title>{print_css}</head><body>{src}</body></html>"
    else:
        body_html = html.escape(fallback_plain or "").replace("\n", "<br>")
        src = (
            f"<!DOCTYPE html><html lang=\"uk\"><head><meta charset=\"UTF-8\">"
            f"<title>{html.escape(title or 'Report')}</title>{print_css}"
            f"<style>body{{font-family:Segoe UI,Arial,sans-serif;font-size:13px;line-height:1.55;color:#1f1912;}}</style>"
            f"</head><body><h1>{html.escape(title or 'Report')}</h1><div>{body_html}</div></body></html>"
        )

    out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    # Use an isolated pure-ASCII temp directory + user-data-dir so Cyrillic filenames
    # and an already-running Edge/Chrome instance on Windows never block PDF creation.
    with tempfile.TemporaryDirectory(prefix="rt_pdf_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        tmp_html = tmp_dir / "report.html"
        tmp_pdf = tmp_dir / "report.pdf"
        tmp_profile = tmp_dir / "profile"
        tmp_profile.mkdir(exist_ok=True)
        tmp_html.write_text(src, encoding="utf-8")

        file_uri = tmp_html.resolve().as_uri()
        popen_kwargs: Dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "timeout": 40,
        }
        if platform.system() == "Windows":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        for headless_flag in ("--headless=new", "--headless"):
            if tmp_pdf.exists():
                try:
                    tmp_pdf.unlink()
                except Exception:
                    pass
            cmd = [
                browser,
                headless_flag,
                "--disable-gpu",
                "--no-sandbox",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={tmp_profile.resolve()}",
                "--allow-file-access-from-files",
                "--no-pdf-header-footer",
                f"--print-to-pdf={tmp_pdf.resolve()}",
                file_uri,
            ]
            try:
                subprocess.run(cmd, **popen_kwargs)
            except Exception:
                continue
            if tmp_pdf.is_file() and tmp_pdf.stat().st_size > 200:
                out_pdf_path.write_bytes(tmp_pdf.read_bytes())
                return True
    return False
