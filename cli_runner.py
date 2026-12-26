"""CLI-agent runner v0.4: deep agy step_update parser + multi-generation ancestor-line prompts."""

from __future__ import annotations

import json
import os
import platform
import shlex
import shutil
import subprocess
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from geo_and_translit import build_routed_databases, generate_multilingual_variants
from storage import (
    get_ancestor_lineage,
    get_artifact_by_id,
    get_case_dir,
    get_person_detail,
    ingest_case_summary,
    load_config,
    match_place_cache,
    record_agent_run,
    sync_artifact_ocr_files,
    update_agent_run,
)


ACTIVE_PROCS: Dict[str, subprocess.Popen] = {}
STOPPED_RUNS: set = set()
PROCS_LOCK = threading.Lock()
OCR_ABLE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".pdf"}


CLI_PRESETS: Dict[str, Dict[str, str]] = {
    "agy_auto": {
        "label": "Antigravity CLI (agy — live stream, auto)",
        "template": 'agy --mode=auto --output-format stream-json {add_dir_flag} -p "{prompt_file_instruction}"',
    },
    "codex": {
        "label": "Codex CLI / ChatGPT (codex — вхід через ChatGPT або API)",
        "template": 'codex exec --skip-git-repo-check --dangerously-bypass-approvals-and-sandbox "{prompt_file_instruction}"',
    },
    "claude": {
        "label": "Claude Code CLI (claude — live stream)",
        "template": 'claude --output-format stream-json --verbose -p "{prompt_file_instruction}"',
    },
    "custom": {
        "label": "Власна команда (Custom CLI)",
        "template": 'agy --mode=auto --output-format stream-json {add_dir_flag} -p "{prompt_file_instruction}"',
    },
}


def extract_cli_executable(template: str) -> str:
    """Return the first executable token from a CLI command template."""
    s = (template or "").strip()
    if not s:
        return ""
    try:
        tokens = shlex.split(s, posix=(platform.system() != "Windows"))
        if tokens:
            return tokens[0].strip().strip('"').strip("'")
    except Exception:
        pass
    return s.split()[0].strip().strip('"').strip("'")


INSTALLABLE_CLIS: Dict[str, Dict[str, Any]] = {
    "codex": {
        "package": "@openai/codex",
        "login_cmd": ["codex", "login"],
        "label": "Codex CLI / ChatGPT",
    },
    "claude": {
        "package": "@anthropic-ai/claude-code",
        "login_cmd": ["claude"],
        "label": "Claude Code CLI",
    },
}

INSTALL_LOCK = threading.Lock()
INSTALL_STATE: Dict[str, Any] = {
    "running": False,
    "target": "",
    "status": "idle",
    "error": "",
    "log": [],
}


def refresh_windows_path() -> str:
    """Reload Machine + User PATH from Windows Registry so newly installed CLIs are found without restart."""
    if platform.system() != "Windows":
        return os.environ.get("PATH", "")
    parts: List[str] = []
    try:
        import winreg  # type: ignore

        for hive, subkey in (
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER, r"Environment"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "Path")
                    if val:
                        parts.extend(p.strip() for p in os.path.expandvars(str(val)).split(";") if p.strip())
            except Exception:
                pass
    except Exception:
        pass
    # Add common Node.js / npm global locations as a safety net
    for extra in (
        os.path.expandvars(r"%ProgramFiles%\nodejs"),
        os.path.expandvars(r"%APPDATA%\npm"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps"),
    ):
        if extra and Path(extra).is_dir():
            parts.append(extra)
    cur = os.environ.get("PATH", "")
    for p in cur.split(";"):
        if p.strip():
            parts.append(p.strip())
    dedup: List[str] = []
    seen = set()
    for p in parts:
        key = p.lower().rstrip("\\")
        if key and key not in seen:
            seen.add(key)
            dedup.append(p)
    merged = ";".join(dedup)
    os.environ["PATH"] = merged
    return merged


def _find_npm_executable() -> Optional[str]:
    refresh_windows_path()
    for candidate in ("npm.cmd", "npm"):
        found = shutil.which(candidate)
        if found:
            return found
    for fallback in (
        Path(os.path.expandvars(r"%ProgramFiles%\nodejs\npm.cmd")),
        Path(os.path.expandvars(r"%ProgramFiles(x86)%\nodejs\npm.cmd")),
    ):
        if fallback.is_file():
            return str(fallback)
    return None


def _resolve_cli_target(exe: str) -> str:
    base = Path(exe or "").stem.lower()
    if base in INSTALLABLE_CLIS:
        return base
    return ""


def check_cli_available(custom_command: str = "") -> Dict[str, Any]:
    """Check whether the configured CLI executable is installed and reachable in PATH."""
    refresh_windows_path()
    cfg = load_config()
    template = (custom_command or cfg.get("cli_command_template") or CLI_PRESETS["agy_auto"]["template"]).strip()
    exe = extract_cli_executable(template)
    resolved = ""
    if exe:
        found = shutil.which(exe)
        if found:
            resolved = found
        elif Path(exe).is_file():
            resolved = str(Path(exe).resolve())
    installed = [name for name in ("agy", "codex", "claude") if shutil.which(name)]
    install_target = _resolve_cli_target(exe)
    return {
        "ok": bool(resolved),
        "executable": exe,
        "resolved_path": resolved,
        "installed": installed,
        "install_target": install_target,
        "auto_install_supported": bool(install_target),
    }


def _append_install_log(line: str) -> None:
    clean = str(line).rstrip("\r\n")
    if not clean:
        return
    with INSTALL_LOCK:
        INSTALL_STATE["log"].append(clean)
        if len(INSTALL_STATE["log"]) > 200:
            INSTALL_STATE["log"] = INSTALL_STATE["log"][-200:]


def get_cli_install_status() -> Dict[str, Any]:
    with INSTALL_LOCK:
        return {
            "running": INSTALL_STATE["running"],
            "target": INSTALL_STATE["target"],
            "status": INSTALL_STATE["status"],
            "error": INSTALL_STATE["error"],
            "log": list(INSTALL_STATE["log"]),
        }


def start_cli_install(target: str) -> Dict[str, Any]:
    """Install Node.js LTS (if missing) + Codex/Claude CLI globally, then launch browser login."""
    tgt = (target or "").strip().lower()
    if tgt not in INSTALLABLE_CLIS:
        raise ValueError(f"Auto-install is not supported for '{target}'.")
    if platform.system() != "Windows":
        raise RuntimeError("Automatic installation is currently supported on Windows only.")

    with INSTALL_LOCK:
        if INSTALL_STATE["running"]:
            return get_cli_install_status()
        INSTALL_STATE["running"] = True
        INSTALL_STATE["target"] = tgt
        INSTALL_STATE["status"] = "running"
        INSTALL_STATE["error"] = ""
        INSTALL_STATE["log"] = [f"[{_ts()}] Starting setup for {INSTALLABLE_CLIS[tgt]['label']}..."]

    spec = INSTALLABLE_CLIS[tgt]

    def _worker() -> None:
        try:
            npm_exe = _find_npm_executable()
            if not npm_exe:
                _append_install_log(f"[{_ts()}] Node.js/npm not found. Installing OpenJS.NodeJS.LTS via winget...")
                winget = shutil.which("winget")
                if not winget:
                    raise RuntimeError("winget not found on this Windows PC. Please install Node.js LTS from https://nodejs.org/")
                r_node = subprocess.run(
                    [
                        winget, "install", "--id", "OpenJS.NodeJS.LTS",
                        "-e", "--accept-source-agreements", "--accept-package-agreements",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                for line in (r_node.stdout or "").splitlines()[-10:]:
                    _append_install_log(line)
                if r_node.returncode != 0:
                    raise RuntimeError(f"Node.js installation failed (code {r_node.returncode}).")
                npm_exe = _find_npm_executable()
                if not npm_exe:
                    raise RuntimeError("Node.js installed, but npm was not found yet. Please restart RootTrace and try again.")
                _append_install_log(f"[{_ts()}] Node.js/npm ready: {npm_exe}")

            pkg = spec["package"]
            _append_install_log(f"[{_ts()}] Running: npm install -g {pkg}")
            proc = subprocess.Popen(
                [npm_exe, "install", "-g", pkg],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                _append_install_log(line)
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(f"npm install failed (exit code {rc}).")

            refresh_windows_path()
            cli_bin = shutil.which(tgt) or shutil.which(f"{tgt}.cmd")
            if not cli_bin:
                raise RuntimeError(f"Installed {pkg}, but '{tgt}' is still not in PATH. Please restart RootTrace.")

            _append_install_log(f"[{_ts()}] Installed successfully: {cli_bin}")
            _append_install_log(f"[{_ts()}] Opening login window in browser...")

            login_cmd = [cli_bin] + spec["login_cmd"][1:]
            creation = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(login_cmd, creationflags=creation)

            with INSTALL_LOCK:
                INSTALL_STATE["status"] = "completed"
                INSTALL_STATE["error"] = ""
            _append_install_log(f"[{_ts()}] Done! Complete sign-in in the browser window, then run Search.")
        except Exception as exc:
            _append_install_log(f"[{_ts()}] ERROR: {exc}")
            with INSTALL_LOCK:
                INSTALL_STATE["status"] = "failed"
                INSTALL_STATE["error"] = str(exc)
        finally:
            with INSTALL_LOCK:
                INSTALL_STATE["running"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return get_cli_install_status()


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _extract_interesting_strings(obj: Any, depth: int = 0) -> List[str]:
    """Recursively pull readable descriptions/tool names/commands/responses from nested agy JSON."""
    if depth > 6 or obj is None:
        return []
    found: List[str] = []
    skip_vals = {
        "step_update", "init", "running", "in_progress", "pending",
        "done", "completed", "success", "true", "false",
    }
    priority_keys = (
        "summary", "title", "description", "response", "final_response", "answer",
        "tool_name", "toolName", "tool", "function_name",
        "command", "cmd", "query", "url", "path", "file_path", "filePath",
        "text", "content", "message", "thought", "reasoning", "name",
    )
    if isinstance(obj, dict):
        for k in priority_keys:
            if k in obj and obj[k]:
                v = obj[k]
                if isinstance(v, str):
                    clean = " ".join(v.split())
                    if clean and clean.lower() not in skip_vals and len(clean) >= 2:
                        found.append(f"{k}: {clean[:150]}" if k in ("command", "cmd", "url", "query", "path", "file_path") else clean[:200])
                elif isinstance(v, (dict, list)):
                    found.extend(_extract_interesting_strings(v, depth + 1))
        # Inspect ALL remaining nested dicts/lists (including step_update, step, payload, parts, etc.)
        for k, v in obj.items():
            if k not in priority_keys and isinstance(v, (dict, list)):
                found.extend(_extract_interesting_strings(v, depth + 1))
    elif isinstance(obj, list):
        for item in obj[:5]:
            found.extend(_extract_interesting_strings(item, depth + 1))

    uniq: List[str] = []
    for item in found:
        if item not in uniq:
            uniq.append(item)
    return uniq[:3]


def format_stream_line(raw_line: str) -> Optional[str]:
    """Convert stream-json (agy / claude / codex) lines into clear human-readable live log lines."""
    s = raw_line.strip()
    if not s:
        return None
    if not s.startswith("{"):
        return raw_line

    try:
        obj = json.loads(s)
    except Exception:
        return raw_line

    if not isinstance(obj, dict):
        return raw_line

    ev = str(obj.get("event") or obj.get("type") or "").lower()

    if ev in ("text_delta", "content_block_delta", "delta"):
        delta = obj.get("delta")
        if isinstance(delta, dict):
            txt = delta.get("text") or delta.get("content") or ""
        else:
            txt = obj.get("text") or obj.get("content") or (delta if isinstance(delta, str) else "")
        return str(txt) if txt else None

    if ev == "init":
        model = obj.get("model") or ""
        return f"🚀 [{_ts()}] Сессия агента запущена" + (f" ({model})" if model else "") + "\n"

    if ev == "step_update":
        hints = _extract_interesting_strings(obj.get("step_update") or obj)
        if hints:
            return f"⚙ [{_ts()}] " + " · ".join(hints) + "\n"
        return None  # suppress empty heartbeat step_update noise

    if any(k in ev for k in ("tool_call", "tool_use", "function_call", "command_start")):
        hints = _extract_interesting_strings(obj)
        return f"🔧 [{_ts()}] " + (" · ".join(hints) if hints else ev) + "\n"

    if any(k in ev for k in ("tool_result", "function_response", "command_end")):
        name = obj.get("tool_name") or obj.get("name") or ""
        status = obj.get("status") or ("ошибка" if obj.get("is_error") or obj.get("error") else "ок")
        return f"✓ [{_ts()}] Результат {name}: {status}\n"

    if ev in ("result", "done", "complete", "completed"):
        status = obj.get("status") or "completed"
        hints = _extract_interesting_strings(obj)
        out = f"\n✅ [{_ts()}] Завершено ({status})\n"
        if hints:
            out += "\n".join(hints) + "\n"
        return out

    if ev == "error" or obj.get("error"):
        err = obj.get("error") or obj.get("message") or s
        return f"\n⚠ [{_ts()}] Ошибка: {err}\n"

    hints = _extract_interesting_strings(obj)
    if hints:
        return f"• [{_ts()}] " + " · ".join(hints) + "\n"
    return None


def build_case_prompt(
    tree_id: str,
    person_xref: str,
    research_goal: str = "",
    hide_living: bool = True,
    scope_mode: str = "single",
    generations: int = 1,
    surname_filter: str = "",
    refresh_mode: bool = False,
) -> str:
    """Create a self-contained, living-redacted research prompt for either 1 person or an ancestor line."""
    detail = get_person_detail(tree_id, person_xref)
    p = detail["person"]
    cfg = load_config()
    skill_path = (cfg.get("skill_path") or "").strip()

    def fmt_rel(rel: Optional[Dict[str, Any]]) -> str:
        if not rel:
            return "неизвестно"
        if hide_living and rel.get("is_living"):
            return "[живой родственник — скрыто по правилам приватности]"
        bits = [rel.get("full_name") or ""]
        if rel.get("birth_date"):
            bits.append(f"род. {rel['birth_date']}")
        if rel.get("birth_place"):
            bits.append(rel["birth_place"])
        if rel.get("death_date"):
            bits.append(f"ум. {rel['death_date']}")
        return ", ".join(b for b in bits if b)

    is_lineage = scope_mode == "lineage" and generations >= 1
    lineage_items = (
        get_ancestor_lineage(
            tree_id=tree_id,
            person_xref=person_xref,
            generations=generations,
            surname_filter=surname_filter,
            hide_living=hide_living,
        )
        if is_lineage
        else []
    )

    if is_lineage:
        surn_note = f" строго по ветке фамилии «{surname_filter.strip()}»" if surname_filter.strip() else " по всем линиям предков"
        default_goal = (
            f"Исследовать линию предков от «{p['full_name']}» на глубину {generations} колен(а){surn_note}: "
            "проверить открытые архивные, военные и фотобазы, выявить новые документы, фотографии и преодолеть тупики (неизвестные родители и места рождения)."
        )
    else:
        default_goal = (
            "Найти дополнительные архивные документы, фото, военные/миграционные записи и установить происхождение (родителей и место рождения) указанного предка."
        )

    goal = research_goal.strip() or default_goal

    lang = cfg.get("language", "uk")
    if lang == "en":
        lang_rule = "- **Output language:** Write `report.html`, `final-report.md`, `tree_todos`, and log commentary strictly in **English**. Keep historical names, places, and quotes in their original script alongside Latin transliteration."
    else:
        lang_rule = "- **Мова звіту:** Пиши `report.html`, `final-report.md`, `tree_todos` та коментарі в лог виключно **українською мовою**. Історичні імена, топоніми та цитати з документів зберігай мовою оригіналу поруч із сучасним поясненням."
    lines = [
        "# Genealogical Research Assignment (Isolated Case)" if lang == "en" else "# Завдання на генеалогічне дослідження (ізольована справа)",
        "",
        "## Methodology & Output Language" if lang == "en" else "## Інструкція щодо методики та мови",
        lang_rule,
    ]
    if skill_path:
        lines.append(
            f"- Используй методику из локального скилла `ex-ussr-kinship-research` по пути: `{skill_path}` (прочитай `SKILL.md` и нужные файлы из `references/`)."
        )
    else:
        lines.append(
            "- Используй методику скилла `ex-ussr-kinship-research`: проверяй первоисточники, разделяй однофамильцев, фиксируй степень достоверности (`hypothesis` / `single-source` / `corroborated`), не ищи и не публикуй данные живых людей."
        )

    if cfg.get("has_familysearch_account", True):
        lines.append(
            "- У пользователя есть активный аккаунт **FamilySearch** в браузере. НЕ пытайся авторизовываться на `familysearch.org` программно; "
            "вместо этого подбирай точные коллекции, записи каталога и номера микрофильмов/DGS и добавляй в `report.html` прямые кликабельные ссылки на FamilySearch для открытия в 1 клик."
        )
    if cfg.get("has_jewishgen_account", True):
        lines.append(
            "- У пользователя есть активный аккаунт **JewishGen** в браузере. НЕ пытайся авторизовываться на `jewishgen.org` или обходить антибот; "
            "вместо этого включай в `report.html` точные названия баз/коллекций JewishGen и готовые ссылки для поиска фамилии (особенно по еврейским веткам, Черте оседлости, ревизским сказкам и метрическим книгам)."
        )

    lines += [
        "- Работай **строго в текущей папке дела** — не обращайся к другим деревьям и не создавай здесь `.venv` или `data/`.",
        "- Коротко комментируй каждый шаг поиска.",
        "- Все найденные фото сохраняй в `uploads/`, а итоговый отчёт сохрани как `report.html` (и при необходимости `final-report.md`).",
        "",
    ]
    if refresh_mode:
        lines += [
            "## Режим ОБНОВЛЕНИЯ ДАННЫХ (повторная проверка)",
            f"- Дата текущего обновления: {datetime.now().strftime('%Y-%m-%d')}.",
            "- В текущей папке уже сохранены результаты предыдущего поиска (`report.html`, `final-report.md`, `requests/`, `search-log.csv`).",
            "- Сначала изучи существующие файлы, **сохрани все ранее подтверждённые находки**, проверь, появились ли новые оцифрованные записи, индексы или фото в архивах, и добавь в `report.html` и `final-report.md` раздел **«Что нового найдено при обновлении»** с датой проверки.",
            "",
        ]
    lines += [
        "## Цель исследования",
        goal,
        "",
    ]

    # Compute geo-routed databases + Cyrillic/Polish/Latin surname variants
    fam_places = []
    for rel in [detail.get("father"), detail.get("mother")] + (detail.get("spouses") or []) + (detail.get("children") or []) + (detail.get("siblings") or []):
        if rel:
            if rel.get("birth_place"):
                fam_places.append(rel["birth_place"])
            if rel.get("residence_place"):
                fam_places.append(rel["residence_place"])
    routed = build_routed_databases(
        given_name=p.get("given_name") or "",
        surname=p.get("surname") or "",
        maiden_surname=p.get("maiden_surname") or "",
        birth_year=p.get("birth_year"),
        birth_place=p.get("birth_place") or "",
        death_place=p.get("death_place") or "",
        residence_place=p.get("residence_place") or "",
        notes=p.get("notes") or "",
        religion_ethnicity=p.get("religion_ethnicity") or "",
        family_places=fam_places,
        has_familysearch_account=bool(cfg.get("has_familysearch_account", True)),
        has_jewishgen_account=bool(cfg.get("has_jewishgen_account", True)),
    )
    cyr_vars = routed["variants"]["cyrillic"] or detail.get("name_variants") or []
    lat_vars = routed["variants"]["latin_polish"] or []
    geo_labels = routed["geo"]["labels"]

    if is_lineage and lineage_items:
        lines.append(f"## Исследуемая линия предков (глубина: {generations} колен" + (f", фильтр фамилии: «{surname_filter.strip()}»" if surname_filter.strip() else "") + ")")
        for item in lineage_items:
            mv = generate_multilingual_variants(item.get("surname") or "", item.get("maiden_surname") or "")
            lat_str = f" | латиница/польск.: {', '.join(mv['latin_polish'][:6])}" if mv["latin_polish"] else ""
            lines.append(
                f"- **[{item['relation_label']}]** {item['full_name']} (`{item['xref']}`) | "
                f"род.: {item.get('birth_date') or '?'} ({item.get('birth_place') or 'место неизвестно'}) | "
                f"ум.: {item.get('death_date') or '?'} ({item.get('death_place') or '—'}) | "
                f"варианты: {', '.join(mv['cyrillic'][:5] or item.get('name_variants') or []) or '—'}{lat_str}"
            )
            if item.get("notes"):
                lines.append(f"  - Заметки: {' '.join(str(item['notes']).split())[:300]}")
        lines.append("")
    else:
        src_label = "отдельная карточка" if tree_id == "_standalone" else "из GEDCOM"
        lines += [
            f"## Карточка исследуемой персоны ({src_label})",
            f"- **ID дела:** `{p['xref']}`",
            f"- **ФИО:** {p['full_name']}",
            f"- **Варианты фамилии (кириллица):** {', '.join(cyr_vars) or p.get('surname') or '—'}",
            f"- **Варианты фамилии (латиница / польский / немецкий):** {', '.join(lat_vars) or '—'}",
            f"- **Рождение:** {p.get('birth_date') or 'неизвестно'} | {p.get('birth_place') or 'место неизвестно'}",
        ]
        if p.get("residence_place"):
            lines.append(f"- **Место проживания:** {p['residence_place']}")
        if p.get("marriage_date") or p.get("spouse_name"):
            lines.append(f"- **Брак:** {p.get('marriage_date') or '?'} | супруг(а): {p.get('spouse_name') or '—'}")
        lines += [
            f"- **Смерть:** {p.get('death_date') or 'неизвестно'} | {p.get('death_place') or '—'}",
            f"- **Захоронение:** {p.get('burial_place') or '—'}",
            f"- **Род занятий:** {p.get('occupation') or '—'}",
        ]
        if p.get("religion_ethnicity"):
            lines.append(f"- **Вероисповедание / национальность:** {p['religion_ethnicity']}")
        lines += [
            f"- **Отец:** {fmt_rel(detail['father'])}",
            f"- **Мать:** {fmt_rel(detail['mother'])}",
        ]
        if detail["spouses"]:
            lines.append("- **Супруги:**")
            for sp in detail["spouses"]:
                marr = f" (брак: {sp.get('marr_date') or '?'}, {sp.get('marr_place') or '?'})" if sp.get("marr_date") or sp.get("marr_place") else ""
                lines.append(f"  - {fmt_rel(sp)}{marr}")
        if detail["children"]:
            lines.append("- **Дети (исторические/неживые):**")
            for ch in detail["children"]:
                lines.append(f"  - {fmt_rel(ch)}")
        if detail.get("siblings"):
            lines.append("- **Братья / сёстры (связанные карточки):**")
            for sb in detail["siblings"]:
                lines.append(f"  - {fmt_rel(sb)}")
        if detail.get("linked_relatives_todos"):
            lines.append("- **Уже найденные факты по связанным родственникам (используй как зацепки в поиске):**")
            for rt in detail["linked_relatives_todos"][:12]:
                src = f" [{rt['source_ref']}]" if rt.get("source_ref") else ""
                lines.append(f"  - {rt['related_name']} ({rt['relation_type']}): {rt['text']}{src}")
        if p.get("notes"):
            lines += ["", "## Семейные заметки из GEDCOM (учитывать как устное свидетельство)", p["notes"]]

    if is_lineage and lineage_items:
        branch_art_sections: List[str] = []
        seen_xrefs: set = set()
        for item in lineage_items:
            ixref = item["xref"]
            if ixref in seen_xrefs:
                continue
            seen_xrefs.add(ixref)
            try:
                sync_artifact_ocr_files(tree_id, ixref)
                idetail = detail if ixref == person_xref else get_person_detail(tree_id, ixref)
            except Exception:
                continue
            iarts = idetail.get("artifacts") or []
            if not iarts:
                continue
            icdir = get_case_dir(tree_id, ixref)
            branch_art_sections.append(
                f"### [{item.get('relation_label') or 'Персона'}] {item.get('full_name') or ixref} (`{ixref}`)"
            )
            for a in iarts:
                rel = (a.get("file_rel_path") or "").strip()
                if rel:
                    loc = rel if ixref == person_xref else str((icdir / rel).resolve())
                else:
                    loc = a.get("source_url") or "без ссылки"
                branch_art_sections.append(
                    f"- [{a['status']}] **{a['title']}** ({a['artifact_type']}) — `{loc}`"
                )
                if a.get("notes"):
                    note_sn = " ".join(str(a["notes"]).split())[:300]
                    branch_art_sections.append(f"  - Заметка: {note_sn}")
                if a.get("ocr_text"):
                    snippet = " ".join(str(a["ocr_text"]).split())[:2000]
                    branch_art_sections.append(f"  - Расшифровка документа: {snippet}")
        if branch_art_sections:
            lines += [
                "",
                "## Уже сохранённые документы, сканы и расшифровки по всей исследуемой ветке",
                "- **ПЕРВЫЙ ШАГ (ОБЯЗАТЕЛЬНО):** перед поиском в онлайн-архивах внимательно изучи все имеющиеся документы и расшифровки по всем персонам этой ветки ниже. Используй извлечённые из них даты, места, приходы, отчества, имена свидетелей и архивные шифры для уточнения поиска и проверки родственных связей между поколениями.",
            ] + branch_art_sections
    else:
        try:
            sync_artifact_ocr_files(tree_id, person_xref)
            detail = get_person_detail(tree_id, person_xref)
        except Exception:
            pass
        if detail["artifacts"]:
            lines += [
                "",
                "## Уже сохранённые артефакты, сканы и расшифровки по этому делу",
                "- Если ниже есть локальные файлы в `uploads/` или готовые расшифровки документов, **обязательно изучи их в первую очередь** и используй извлечённые даты, приходы, отчества, имена свидетелей и архивные шифры для уточнения поиска.",
            ]
            seen_groups = set()
            grouped_map: Dict[str, List[Dict[str, Any]]] = {}
            for a in detail["artifacts"]:
                gid = (a.get("group_id") or "").strip()
                if gid:
                    grouped_map.setdefault(gid, []).append(a)
            for a in detail["artifacts"]:
                gid = (a.get("group_id") or "").strip()
                if gid and len(grouped_map.get(gid, [])) >= 2:
                    if gid in seen_groups:
                        continue
                    seen_groups.add(gid)
                    pages = sorted(grouped_map[gid], key=lambda x: (x.get("page_num") or 0, x.get("title") or ""))
                    gtitle = pages[0].get("group_title") or pages[0].get("title") or "Многостраничный документ"
                    lines.append(f"- [{pages[0]['status']}] **Многостраничный документ: {gtitle}** ({len(pages)} стр., {pages[0]['artifact_type']}) — изучи все страницы как единый документ:")
                    for pg in pages:
                        loc = pg.get("file_rel_path") or pg.get("source_url") or "без ссылки"
                        lines.append(f"  - Стр. {pg.get('page_num') or ''}: `{loc}`")
                        if pg.get("ocr_text"):
                            snippet = " ".join(str(pg["ocr_text"]).split())[:2000]
                            lines.append(f"    - Расшифровка: {snippet}")
                else:
                    loc = a.get("file_rel_path") or a.get("source_url") or "без ссылки"
                    lines.append(f"- [{a['status']}] **{a['title']}** ({a['artifact_type']}) — `{loc}`")
                    if a.get("ocr_text"):
                        snippet = " ".join(str(a["ocr_text"]).split())[:2000]
                        lines.append(f"  - Расшифровка документа: {snippet}")

    if detail["search_logs"]:
        lines += ["", "## Уже проверенные базы (не дублировать без новых зацепок)"]
        for s in detail["search_logs"]:
            lines.append(f"- {s['source_name']} ({s['outcome']}): {s['query_text']} — {s['notes']}")

    matched_places = match_place_cache(
        [p.get("birth_place") or "", p.get("death_place") or "", p.get("residence_place") or ""] + fam_places
    )
    if matched_places:
        lines += [
            "",
            "## Известные привязки «Место → Приход / Архив» (справочный ориентир)",
            "- Это сохранённые пользователем ориентиры по географии; учитывай возможные переезды внутри губернии (например, для духовного сословия, чиновников или военных).",
        ]
        for mp in matched_places:
            parts = [f"**{mp['place_label']}**"]
            if mp.get("parish"):
                parts.append(f"приход: {mp['parish']}")
            if mp.get("uezd_region"):
                parts.append(f"уезд/регион: {mp['uezd_region']}")
            if mp.get("archive_name"):
                parts.append(f"архив: {mp['archive_name']}")
            if mp.get("fund_hint"):
                parts.append(f"фонды: {mp['fund_hint']}")
            if mp.get("archive_email"):
                parts.append(f"e-mail: {mp['archive_email']}")
            if mp.get("archive_url"):
                parts.append(f"URL: {mp['archive_url']}")
            if mp.get("notes"):
                parts.append(f"зам.: {mp['notes']}")
            lines.append("- " + " | ".join(parts))

    lines += [
        "",
        "## Приоритетные базы данных по географии дела" + (
            f" ({', '.join(geo_labels)})"
            if geo_labels
            else " (география не указана — поиск по ВСЕМ доступным базам)"
        ),
        "- При поиске по польским, галицийским, западным и еврейским базам **обязательно** проверяй все латинские/польские/немецкие варианты написания фамилии из списка выше.",
    ]
    if routed["geo"].get("geo_unknown"):
        lines.append(
            "- Географическая привязка персоны не задана — обязательно проверь **все** доступные открытые базы из списка ниже (Украина, Польша, Беларусь/Балтия, РФ, военные и репрессионные архивы, еврейские базы)."
        )
    for tgt in routed["agy_targets"]:
        lines.append(f"- {tgt}")

    lines += [
        "",
        "## Ожидаемый результат",
        "1. Проверить все релевантные открытые и транскрибированные базы из списка выше (включая Яндекс Архивы, Великія описи, НашиПредки, ВГД, Familio, Archival.name, PRA.in.ua, Ridni, Geneteka, BaSIA, JRI-Poland, Arolsen Archives, СВРТ, Духовенство РПЦ, Инкери.ру, Toldot — согласно географии дела; если география не указана — по всем доступным базам).",
        "2. **Кликабельные ссылки на КАЖДУЮ найденную запись (СТРОГО БЕЗ ГЛАВНЫХ СТРАНИЦ):** везде в `report.html` и `final-report.md`, где упоминается конкретная найденная запись, ветка форума, статья Викитеки, индекс, скан или акт, ставь в `href` **ТОЛЬКО точный глубокий URL** конкретной страницы/поста/акта, реально полученный из поиска или открытой страницы (например `https://forum.vgd.ru/post/...` или `https://uk.wikisource.org/wiki/Архів:...`). **СТРОГО ЗАПРЕЩЕНО** подставлять ссылку на главную страницу/корень домена (`https://forum.vgd.ru/`, `https://uk.wikisource.org/`, `https://pamyat-naroda.ru/` и т.п.) под видом ссылки на конкретную запись! Если точный глубокий URL не сохранился — вместо корня сайта ставь точную поисковую ссылку с запросом (например `https://www.google.com/search?q=site:forum.vgd.ru+%22Фамилия%22+%22Город%22`) либо пиши обычным текстом без ссылки с пометкой *(прямой URL не получен)*. Никогда не выдумывай несуществующие URL.",
        "3. Сохранить найденные сканы/фото в `uploads/` и сформировать `report.html` (и `final-report.md`) с кликабельными ссылками и архивными шифрами.",
        "4. Если для продолжения нужен запрос в архив — подготовить готовый черновик письма в папке `requests/` (для епархиальных архивов Польши, например Archiwum Diecezjalne we Włocławku, проверяй шифры дел в их онлайн-каталоге и указывай точный e-mail архива).",
        "5. **Структурированный итог `search_summary.json` (ОБЯЗАТЕЛЬНО):** в конце работы сохрани в текущей папке дела файл `search_summary.json` в UTF-8 со следующей структурой (чтобы KinshipDesk автоматически заполнил «Журнал проверок», чек-лист «Что внести в древо» и кэш приходов/архивов):",
        '```json',
        '{',
        '  "checked_sources": [',
        '    {"source_name": "Geneteka", "query_text": "Skulski", "outcome": "found", "notes": "акт смерти 1899 № 39", "url": "https://..."},',
        '    {"source_name": "Arolsen Archives", "query_text": "Skulski", "outcome": "not_found", "notes": "совпадений нет", "url": "https://..."}',
        '  ],',
        '  "tree_todos": [',
        '    {"fact_type": "death", "text": "Добавить дату смерти: 1899 (акт № 39, par. Izbica Kujawska)", "source_ref": "Geneteka", "source_url": "https://...", "confidence": "corroborated"}',
        '  ],',
        '  "place_hints": [',
        '    {"place_name": "Izbica Kujawska", "parish": "par. Izbica Kujawska", "uezd_region": "Kujawy", "archive_name": "AD Włocławek / AP Toruń", "fund_hint": "метрики XIX в.", "archive_email": "archiwum@diecezja.wloclawek.pl"}',
        '  ]',
        '}',
        '```',
        "   - Допустимые значения `outcome`: `found`, `partial`, `not_found`, `blocked`. В `tree_todos` включай только конкретные новые/уточнённые факты (даты, места, имена родителей/супругов/детей, номера актов), которые стоит внести в MyHeritage.",
    ]
    return "\n".join(lines)


def _expand_command(template: str, prompt_path: Path, cdir: Path, skill_path: str, instruction: str) -> str:
    add_dir_flag = f'--add-dir "{skill_path}"' if skill_path else ""
    cmd_str = template.strip()
    cmd_str = cmd_str.replace("{add_dir_flag}", add_dir_flag)
    cmd_str = cmd_str.replace("{prompt_file}", str(prompt_path))
    cmd_str = cmd_str.replace("{case_dir}", str(cdir))
    cmd_str = cmd_str.replace("{prompt_file_instruction}", instruction)
    while "  " in cmd_str:
        cmd_str = cmd_str.replace("  ", " ")
    return cmd_str


def _find_unrecognized_artifacts(tree_id: str, person_xref: str, cdir: Path) -> List[Dict[str, Any]]:
    """Sync any .ocr.txt files on disk and return local image/PDF artifacts without OCR text yet."""
    try:
        sync_artifact_ocr_files(tree_id, person_xref)
    except Exception:
        pass
    detail = get_person_detail(tree_id, person_xref)
    pending: List[Dict[str, Any]] = []
    for art in detail.get("artifacts") or []:
        if (art.get("artifact_type") or "").strip().lower() != "document":
            continue
        rel = (art.get("file_rel_path") or "").strip()
        if not rel:
            continue
        if (art.get("ocr_text") or "").strip():
            continue
        fp = cdir / rel
        if fp.is_file() and fp.suffix.lower() in OCR_ABLE_EXTS:
            pending.append(art)
    return pending


def _collect_scope_targets(
    tree_id: str,
    person_xref: str,
    scope_mode: str = "single",
    generations: int = 1,
    surname_filter: str = "",
    hide_living: bool = True,
) -> List[Dict[str, Any]]:
    """Return all person records covered by the current search scope (1 person or full ancestor branch)."""
    if scope_mode == "lineage" and generations >= 1:
        items = get_ancestor_lineage(
            tree_id=tree_id,
            person_xref=person_xref,
            generations=generations,
            surname_filter=surname_filter,
            hide_living=hide_living,
        )
        if items:
            return items
    detail = get_person_detail(tree_id, person_xref)
    person = dict(detail["person"])
    person.setdefault("relation_label", "Исходная персона")
    return [person]


def _find_unrecognized_artifacts_for_scope(
    tree_id: str,
    targets: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Collect unrecognized local document scans/PDFs across all persons in the search scope."""
    pending: List[Dict[str, Any]] = []
    seen_keys: set = set()
    for target in targets:
        owner_xref = target.get("xref") or ""
        if not owner_xref:
            continue
        owner_cdir = get_case_dir(tree_id, owner_xref)
        try:
            arts = _find_unrecognized_artifacts(tree_id, owner_xref, owner_cdir)
        except Exception:
            arts = []
        for art in arts:
            dedup_key = (owner_xref, art.get("id") or art.get("file_rel_path") or "")
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            pending.append({
                "owner_xref": owner_xref,
                "owner_name": target.get("full_name") or owner_xref,
                "owner_relation": target.get("relation_label") or "",
                "owner_cdir": owner_cdir,
                "artifact": art,
            })
    return pending


def _run_subprocess_streaming(
    run_id: str,
    cmd_str: str,
    cdir: Path,
    log_path: Path,
    raw_log_path: Path,
) -> int:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        cmd_str,
        cwd=str(cdir),
        shell=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
    )
    with PROCS_LOCK:
        ACTIVE_PROCS[run_id] = proc
    assert proc.stdout is not None
    with log_path.open("a", encoding="utf-8", errors="replace") as lf, raw_log_path.open(
        "a", encoding="utf-8", errors="replace"
    ) as rf:
        for raw_line in proc.stdout:
            rf.write(raw_line)
            rf.flush()
            formatted = format_stream_line(raw_line)
            if formatted:
                lf.write(formatted)
                lf.flush()
    return proc.wait()


def start_cli_run(
    tree_id: str,
    person_xref: str,
    research_goal: str = "",
    custom_command: str = "",
    quick_test: bool = False,
    scope_mode: str = "single",
    generations: int = 1,
    surname_filter: str = "",
    refresh_mode: bool = False,
) -> Dict[str, Any]:
    cfg = load_config()
    hide_living = bool(cfg.get("hide_living_in_agent", True))
    skill_path = (cfg.get("skill_path") or "").strip()
    lang = cfg.get("language", "uk")
    cdir = get_case_dir(tree_id, person_xref)

    is_lineage = scope_mode == "lineage" and generations >= 1
    pending_ocr: List[Dict[str, Any]] = []
    if quick_test:
        prompt_text = "CLI connection test: reply with one line 'READY' and print the current working directory."
        instruction = prompt_text
    else:
        scope_targets = _collect_scope_targets(
            tree_id=tree_id,
            person_xref=person_xref,
            scope_mode=scope_mode,
            generations=generations,
            surname_filter=surname_filter,
            hide_living=hide_living,
        )
        pending_ocr = _find_unrecognized_artifacts_for_scope(tree_id, scope_targets)
        prompt_text = build_case_prompt(
            tree_id,
            person_xref,
            research_goal=research_goal,
            hide_living=hide_living,
            scope_mode=scope_mode,
            generations=generations,
            surname_filter=surname_filter,
            refresh_mode=refresh_mode,
        )
        instruction = "Прочитай и выполни задание из файла task_prompt.md в текущей папке."

    prompt_path = cdir / "task_prompt.md"
    if not quick_test:
        prompt_path.write_text(prompt_text, encoding="utf-8")

    template = (custom_command or cfg.get("cli_command_template") or CLI_PRESETS["agy_auto"]["template"]).strip()
    cmd_str = _expand_command(template, prompt_path, cdir, skill_path, instruction)

    run_id = f"run_{uuid.uuid4().hex[:8]}"
    log_path = cdir / "agent_logs" / f"{run_id}.log"
    raw_log_path = cdir / "agent_logs" / f"{run_id}.raw.jsonl"
    prefix = "ОБНОВЛЕНИЕ ДАННЫХ · " if (refresh_mode and not quick_test) else ""
    mode_label = (
        "ТЕСТ CLI"
        if quick_test
        else prefix + (
            f"ЗАПУСК ПО ЛИНИИ ({generations} кол." + (f", фамилия: {surname_filter.strip()}" if surname_filter.strip() else "") + ")"
            if scope_mode == "lineage"
            else "ЗАПУСК ПО ПЕРСОНЕ"
        )
    )
    ocr_notice = ""
    if pending_ocr:
        owners_cnt = len({item["owner_xref"] for item in pending_ocr})
        if is_lineage:
            ocr_notice = (
                f"Branch Auto-OCR: {len(pending_ocr)} unrecognized document(s) across {owners_cnt} person(s) in this branch will be transcribed before search.\n"
                if lang == "en"
                else f"Авто-OCR по гілці: знайдено {len(pending_ocr)} нерозпізнаних документів у {owners_cnt} персон(и) — спочатку розшифруємо документи гілки, потім запустимо пошук.\n"
            )
        else:
            ocr_notice = (
                f"Auto-OCR: {len(pending_ocr)} unrecognized document(s) will be transcribed before search.\n"
                if lang == "en"
                else f"Авто-OCR: знайдено {len(pending_ocr)} нерозпізнаних документів — спочатку розшифруємо документи, потім запустимо пошук.\n"
            )
    log_path.write_text(
        f"[{datetime.now().isoformat(timespec='seconds')}] {mode_label}\n"
        f"{ocr_notice}"
        f"Команда: {cmd_str}\n"
        f"Папка дела: {cdir}\n"
        f"Ожидание потока событий от CLI...\n\n",
        encoding="utf-8",
    )

    run_meta = {
        "id": run_id,
        "person_xref": person_xref,
        "cli_command": cmd_str,
        "prompt_text": prompt_text,
        "status": "running",
        "log_file": str(log_path),
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "finished_at": None,
        "exit_code": None,
    }
    record_agent_run(tree_id, run_meta)

    def _worker():
        exit_code: Optional[int] = None
        status = "completed"
        try:
            # Stage 1 (optional): Auto-OCR any unrecognized local document scans/PDFs across the search scope
            if pending_ocr and not quick_test:
                owners_cnt = len({item["owner_xref"] for item in pending_ocr})
                with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                    if lang == "en":
                        scope_txt = f" ({len(pending_ocr)} doc(s) across {owners_cnt} person(s))" if is_lineage else f" ({len(pending_ocr)})"
                        lf.write(f"\n=== STAGE 1/2: AUTO-OCR OF ATTACHED DOCUMENTS{scope_txt} ===\n")
                    else:
                        scope_txt = f" ({len(pending_ocr)} док. у {owners_cnt} персон(и) гілки)" if is_lineage else f" ({len(pending_ocr)} шт.)"
                        lf.write(f"\n=== ЕТАП 1/2: АВТОМАТИЧНЕ РОЗПІЗНАВАННЯ ДОКУМЕНТІВ{scope_txt} ===\n")

                ocr_instruction = "Прочитай и выполни задание по распознаванию документа из файла task_ocr_prompt.md в текущей папке."

                for idx, item in enumerate(pending_ocr, 1):
                    with PROCS_LOCK:
                        if run_id in STOPPED_RUNS:
                            status = "stopped"
                            exit_code = -1
                            return
                    owner_xref = item["owner_xref"]
                    owner_name = item["owner_name"]
                    owner_cdir = item["owner_cdir"]
                    art = item["artifact"]
                    art_title = art.get("title") or art.get("file_rel_path") or f"#{idx}"
                    label = f"{owner_name} — {art_title}" if is_lineage else art_title
                    with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                        if lang == "en":
                            lf.write(f"\n[{_ts()}] OCR {idx}/{len(pending_ocr)}: {label}\n")
                        else:
                            lf.write(f"\n[{_ts()}] Розпізнавання {idx}/{len(pending_ocr)}: {label}\n")

                    ocr_prompt_path = owner_cdir / "task_ocr_prompt.md"
                    ocr_prompt_text = build_ocr_prompt(tree_id, owner_xref, art)
                    ocr_prompt_path.write_text(ocr_prompt_text, encoding="utf-8")
                    ocr_cmd_str = _expand_command(template, ocr_prompt_path, owner_cdir, skill_path, ocr_instruction)
                    ocr_code = _run_subprocess_streaming(run_id, ocr_cmd_str, owner_cdir, log_path, raw_log_path)

                    try:
                        sync_artifact_ocr_files(tree_id, owner_xref)
                        ingest_case_summary(tree_id, owner_xref, run_id=run_id)
                    except Exception:
                        pass

                    with PROCS_LOCK:
                        if run_id in STOPPED_RUNS:
                            status = "stopped"
                            exit_code = -1
                            return

                    if ocr_code != 0:
                        with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                            if lang == "en":
                                lf.write(f"\n[OCR warning: exit code {ocr_code} for {label}, continuing]\n")
                            else:
                                lf.write(f"\n[Попередження OCR: код {ocr_code} для {label}, продовжуємо]\n")

                # Rebuild main search prompt so newly recognized OCR texts are included!
                enriched_prompt = build_case_prompt(
                    tree_id,
                    person_xref,
                    research_goal=research_goal,
                    hide_living=hide_living,
                    scope_mode=scope_mode,
                    generations=generations,
                    surname_filter=surname_filter,
                    refresh_mode=refresh_mode,
                )
                prompt_path.write_text(enriched_prompt, encoding="utf-8")
                with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                    if lang == "en":
                        lf.write("\n=== STAGE 2/2: ARCHIVAL SEARCH USING TRANSCRIBED DOCUMENTS ===\n\n")
                    else:
                        lf.write("\n=== ЕТАП 2/2: ОСНОВНИЙ АРХІВНИЙ ПОШУК З УРАХУВАННЯМ РОЗПІЗНАНИХ ДОКУМЕНТІВ ===\n\n")

            with PROCS_LOCK:
                if run_id in STOPPED_RUNS:
                    status = "stopped"
                    exit_code = -1
                    return

            exit_code = _run_subprocess_streaming(run_id, cmd_str, cdir, log_path, raw_log_path)
            with PROCS_LOCK:
                was_stopped = run_id in STOPPED_RUNS
            if was_stopped:
                status = "stopped"
                exit_code = -1
            elif exit_code != 0:
                status = "failed"
                with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                    lf.write(f"\n[Код завершения: {exit_code}]\n")
        except Exception as exc:
            status = "failed"
            with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                lf.write(f"\n[ОШИБКА ЗАПУСКА] {exc}\n")
        finally:
            with PROCS_LOCK:
                ACTIVE_PROCS.pop(run_id, None)
                STOPPED_RUNS.discard(run_id)
            try:
                sync_artifact_ocr_files(tree_id, person_xref)
                ingest_case_summary(tree_id, person_xref, run_id=run_id)
            except Exception:
                pass
            update_agent_run(tree_id, run_id, status=status, exit_code=exit_code)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return run_meta


def stop_cli_run(tree_id: str, run_id: str) -> bool:
    with PROCS_LOCK:
        STOPPED_RUNS.add(run_id)
        proc = ACTIVE_PROCS.get(run_id)
    if proc and proc.poll() is None:
        if platform.system() == "Windows":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            proc.terminate()
    try:
        update_agent_run(tree_id, run_id, status="stopped", exit_code=-1)
        return True
    except Exception:
        return False



def build_ocr_prompt(tree_id: str, person_xref: str, artifact: Dict[str, Any]) -> str:
    detail = get_person_detail(tree_id, person_xref)
    p = detail["person"]
    cfg = load_config()
    lang = cfg.get("language", "uk")
    rel_path = (artifact.get("file_rel_path") or "").strip()
    out_ocr_rel = str(Path(rel_path).with_name(Path(rel_path).stem + ".ocr.txt")).replace("\\", "/")
    father = (detail.get("father") or {}).get("full_name") or ("unknown" if lang == "en" else "невідомо")
    mother = (detail.get("mother") or {}).get("full_name") or ("unknown" if lang == "en" else "невідомо")

    if lang == "en":
        lines = [
            "# Task: Verbatim OCR & Transcription of Historical Document / Scan",
            "",
            "## Person Context (to accurately read handwritten surnames & place names)",
            f"- **Person:** {p['full_name']} (born: {p.get('birth_date') or '?'}, {p.get('birth_place') or 'unknown'}; died: {p.get('death_date') or '?'})",
            f"- **Parents:** father — {father}; mother — {mother}",
            f"- **Surname variants:** {', '.join(detail.get('name_variants') or []) or p.get('surname') or '—'}",
            "",
            "## File to Transcribe",
            f"- **Title:** {artifact.get('title') or rel_path}",
            f"- **Local path inside current case folder:** `{rel_path}`",
            "",
            "## Instructions",
            f"1. Open and carefully read `{rel_path}` (including handwriting, old orthography, Polish/Latin/Ukrainian/Russian/German text, stamps, margin notes, and act numbers).",
            "2. **CRITICAL — DO NOT TRANSLATE:** Produce the transcription **STRICTLY in the original language and script of the document itself** (e.g., if the document is in Russian, transcribe in Russian; if Polish, transcribe in Polish; if Ukrainian, in Ukrainian; if Latin, in Latin). Never translate the transcription into English or Ukrainian regardless of the UI language.",
            f"3. **REQUIRED:** Save the verbatim original-language transcription in UTF-8 to `{out_ocr_rel}` inside the current case folder (RootTrace will display it side-by-side with the scan for user verification and reuse it in future searches).",
            "4. If the document reveals new facts missing from the person's card (dates, places, parish, parents, witnesses, act numbers), add them to `search_summary.json` (`tree_todos` in English, and `place_hints`), preserving any existing entries in `search_summary.json`.",
            "5. Output a brief confirmation in the log.",
        ]
    else:
        lines = [
            "# Завдання: точне розпізнавання та розшифровка історичного документа / скану",
            "",
            "## Контекст персони (для точного читання рукописних прізвищ і топонімів)",
            f"- **Персона:** {p['full_name']} (нар.: {p.get('birth_date') or '?'}, {p.get('birth_place') or 'невідомо'}; пом.: {p.get('death_date') or '?'})",
            f"- **Батьки:** батько — {father}; мати — {mother}",
            f"- **Варіанти прізвища:** {', '.join(detail.get('name_variants') or []) or p.get('surname') or '—'}",
            "",
            "## Файл для розпізнавання",
            f"- **Назва:** {artifact.get('title') or rel_path}",
            f"- **Локальний шлях у поточній папці справи:** `{rel_path}`",
            "",
            "## Що потрібно зробити",
            f"1. Відкрий і уважно прочитай зображення/PDF `{rel_path}` (включно з рукописним текстом, старою орфографією, штампами, помітками на полях і номерами актів).",
            "2. **КРИТИЧНО ВАЖЛИВО — НЕ ПЕРЕКЛАДАТИ:** зроби розшифровку **СТРОГО мовою оригіналу самого документа** (якщо документ польською — розшифровуй польською; якщо російською — російською; якщо українською — українською; якщо латиною — латиною). Ніколи не перекладай текст розшифровки незалежно від мови інтерфейсу програми.",
            f"3. **ОБОВ'ЯЗКОВО** збережи розшифровку мовою оригіналу в UTF-8 у файл `{out_ocr_rel}` у поточній папці справи (RootTrace покаже її поруч із фото для перевірки та використовуватиме в подальших пошуках).",
            "4. Якщо в документі є нові факти, яких ще немає в картці персони (дати, місця, парафія, батьки, свідки, номери актів), додай їх у `search_summary.json` (у масив `tree_todos` українською, а парафії/архіви — у `place_hints`), не видаляючи наявні записи.",
            "5. Коротко виведи підсумок у лог.",
        ]
    return "\n".join(lines)


def start_ocr_run(tree_id: str, person_xref: str, artifact_id: str) -> Dict[str, Any]:
    artifact = get_artifact_by_id(tree_id, artifact_id)
    rel_path = (artifact.get("file_rel_path") or "").strip()
    cdir = get_case_dir(tree_id, person_xref)
    if not rel_path or not (cdir / rel_path).is_file():
        raise FileNotFoundError("Локальный файл документа не найден в папке дела.")

    cfg = load_config()
    skill_path = (cfg.get("skill_path") or "").strip()
    prompt_text = build_ocr_prompt(tree_id, person_xref, artifact)
    prompt_path = cdir / "task_ocr_prompt.md"
    prompt_path.write_text(prompt_text, encoding="utf-8")

    instruction = "Прочитай и выполни задание по распознаванию документа из файла task_ocr_prompt.md в текущей папке."
    template = (cfg.get("cli_command_template") or CLI_PRESETS["agy_auto"]["template"]).strip()
    cmd_str = _expand_command(template, prompt_path, cdir, skill_path, instruction)

    run_id = f"run_{uuid.uuid4().hex[:8]}"
    log_path = cdir / "agent_logs" / f"{run_id}.log"
    raw_log_path = cdir / "agent_logs" / f"{run_id}.raw.jsonl"
    art_title = artifact.get("title") or rel_path
    log_path.write_text(
        f"[{datetime.now().isoformat(timespec='seconds')}] OCR / РОЗПІЗНАВАННЯ ДОКУМЕНТА · {art_title}\n"
        f"Файл: {rel_path}\n"
        "Ожидание потока событий от CLI...\n\n",
        encoding="utf-8",
    )

    run_meta = {
        "id": run_id,
        "person_xref": person_xref,
        "cli_command": cmd_str,
        "prompt_text": prompt_text,
        "status": "running",
        "log_file": str(log_path),
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "finished_at": None,
        "exit_code": None,
    }
    record_agent_run(tree_id, run_meta)

    def _worker():
        exit_code: Optional[int] = None
        status = "completed"
        try:
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.Popen(
                cmd_str,
                cwd=str(cdir),
                shell=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
            with PROCS_LOCK:
                ACTIVE_PROCS[run_id] = proc
            assert proc.stdout is not None
            with log_path.open("a", encoding="utf-8", errors="replace") as lf, raw_log_path.open(
                "a", encoding="utf-8", errors="replace"
            ) as rf:
                for raw_line in proc.stdout:
                    rf.write(raw_line)
                    rf.flush()
                    formatted = format_stream_line(raw_line)
                    if formatted:
                        lf.write(formatted)
                        lf.flush()
            exit_code = proc.wait()
            if exit_code != 0:
                status = "failed"
                with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                    lf.write(f"\n[Код завершения: {exit_code}]\n")
        except Exception as exc:
            status = "failed"
            with log_path.open("a", encoding="utf-8", errors="replace") as lf:
                lf.write(f"\n[ОШИБКА ЗАПУСКА] {exc}\n")
        finally:
            with PROCS_LOCK:
                ACTIVE_PROCS.pop(run_id, None)
            try:
                sync_artifact_ocr_files(tree_id, person_xref)
                ingest_case_summary(tree_id, person_xref, run_id=run_id)
            except Exception:
                pass
            update_agent_run(tree_id, run_id, status=status, exit_code=exit_code)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return run_meta
