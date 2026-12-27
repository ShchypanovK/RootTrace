"""Isolated multi-tree SQLite and filesystem storage for KinshipDesk v0.4."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import csv
import uuid
import urllib.parse
import urllib.request
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from gedcom_parser import ParsedFamily, ParsedPerson, generate_name_variants, parse_gedcom_bytes


import sys as _sys
BASE_DIR = Path(_sys.executable).resolve().parent if getattr(_sys, "frozen", False) else Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TREES_DIR = DATA_DIR / "trees"
STANDALONE_TREE_ID = "_standalone"
TREES_INDEX_PATH = DATA_DIR / "trees_index.json"
CONFIG_PATH = DATA_DIR / "config.json"
BACKUPS_DIR = DATA_DIR / "backups"
PLACE_CACHE_PATH = DATA_DIR / "place_cache.json"


DEFAULT_CONFIG: Dict[str, Any] = {
    "cli_preset": "agy_auto",
    "cli_command_template": 'agy --mode=auto --output-format stream-json {add_dir_flag} -p "{prompt_file_instruction}"',
    "skill_path": "",
    "hide_living_in_agent": True,
    "has_familysearch_account": True,
    "has_jewishgen_account": True,
    "has_myheritage_account": True,
    "language": "uk",
    "last_seen_version": "",
}


IGNORED_CASE_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules", "agent_logs", "data"}
SERVICE_FILENAMES = {
    "task_prompt.md",
    "case-intake.yaml",
    "research-state.md",
    "artifact-register.csv",
    "claims-register.csv",
    "person-register.csv",
    "relationship-register.csv",
    "search-log.csv",
    "search_summary.json",
}


def _norm_ru(value: Optional[str]) -> str:
    return (value or "").lower().replace("ё", "е")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TREES_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        initial_cfg = dict(DEFAULT_CONFIG)
        try:
            from updater import APP_VERSION as _INIT_APP_VER
            initial_cfg["last_seen_version"] = _INIT_APP_VER
        except Exception:
            pass
        CONFIG_PATH.write_text(json.dumps(initial_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    if not TREES_INDEX_PATH.exists():
        TREES_INDEX_PATH.write_text("[]", encoding="utf-8")
    if not PLACE_CACHE_PATH.exists():
        PLACE_CACHE_PATH.write_text("[]", encoding="utf-8")


def _detect_bundled_skill_path() -> str:
    candidate = BASE_DIR / "skills" / "ex-ussr-kinship-research"
    if (candidate / "SKILL.md").is_file():
        return str(candidate)
    return ""


def load_config() -> Dict[str, Any]:
    ensure_dirs()
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        merged = {**DEFAULT_CONFIG, **cfg}
    except Exception:
        merged = dict(DEFAULT_CONFIG)
    if merged.get("cli_preset") == "agy_full":
        merged["cli_preset"] = "agy_auto"
    cur_tpl = (merged.get("cli_command_template") or "").strip()
    if cur_tpl.startswith("codex exec") and "--sandbox workspace-write" in cur_tpl and "--dangerously-bypass-approvals-and-sandbox" not in cur_tpl:
        merged["cli_command_template"] = 'codex exec --skip-git-repo-check --dangerously-bypass-approvals-and-sandbox "{prompt_file_instruction}"'

    cur_sp = (merged.get("skill_path") or "").strip()
    if not cur_sp or not Path(cur_sp).is_dir():
        bundled = _detect_bundled_skill_path()
        if bundled:
            merged["skill_path"] = bundled
    return merged


def save_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    cfg = load_config()
    cfg.update(updates)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def _load_trees_index() -> List[Dict[str, Any]]:
    ensure_dirs()
    try:
        return json.loads(TREES_INDEX_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_trees_index(items: List[Dict[str, Any]]) -> None:
    ensure_dirs()
    TREES_INDEX_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_").lower()
    return slug[:28] or "tree"


def ensure_standalone_workspace() -> Path:
    ensure_dirs()
    sdir = TREES_DIR / STANDALONE_TREE_ID
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "cases").mkdir(exist_ok=True)
    conn = _connect_tree_db(sdir)
    try:
        _init_tree_schema(conn)
    finally:
        conn.close()
    return sdir


def get_tree_dir(tree_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", tree_id)
    if not safe_id or safe_id != tree_id:
        raise ValueError("Invalid tree_id")
    if safe_id == STANDALONE_TREE_ID:
        return ensure_standalone_workspace()
    path = TREES_DIR / safe_id
    if not path.exists():
        raise FileNotFoundError(f"Tree not found: {tree_id}")
    return path


def get_case_dir(tree_id: str, person_xref: str) -> Path:
    tdir = get_tree_dir(tree_id)
    safe_person = re.sub(r"[^a-zA-Z0-9_-]", "", person_xref)
    cdir = tdir / "cases" / safe_person
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / "uploads").mkdir(exist_ok=True)
    (cdir / "agent_logs").mkdir(exist_ok=True)
    return cdir


def _extract_letter_title(p: Path, rel_posix: str) -> str:
    if not rel_posix.lower().startswith("requests/") or p.suffix.lower() not in {".md", ".txt"}:
        return ""
    try:
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()[:15]:
            s = ln.strip()
            if s.startswith("#"):
                return s.lstrip("#").strip().replace("**", "")[:90]
            if s.lower().startswith("тема:"):
                return s[5:].strip().replace("**", "")[:90]
    except Exception:
        pass
    return ""


def list_case_files(cdir: Path) -> List[Dict[str, Any]]:
    """List research files inside a case folder, marking service/technical files so UI hides them by default."""
    files: List[Dict[str, Any]] = []
    if not cdir.exists():
        return files
    for f in sorted(cdir.rglob("*")):
        if not f.is_file():
            continue
        rel_parts = f.relative_to(cdir).parts
        if any(part in IGNORED_CASE_DIRS or part.startswith(".") for part in rel_parts):
            continue
        if f.suffix.lower() in (".pyc", ".pyo"):
            continue
        rel = f.relative_to(cdir).as_posix()
        top_dir = rel_parts[0] if len(rel_parts) > 1 else ""
        is_service = (
            f.name in SERVICE_FILENAMES
            or top_dir in ("sources",)
            or f.suffix.lower() in (".json", ".jsonl", ".yaml", ".yml", ".csv")
            or f.name.lower() == "readme.md"
        )
        files.append({
                "rel_path": rel,
                "size": f.stat().st_size,
                "is_service": is_service,
                "display_title": _extract_letter_title(f, rel),
            })
        if len(files) >= 80:
            break
    # Sort primary deliverables first (report.html, final-report.md, requests/, uploads/, photos/)
    files.sort(key=lambda x: (x["is_service"], x["rel_path"] != "report.html", x["rel_path"]))
    return files


_INITIALIZED_DBS: set = set()


def _connect_tree_db(tree_dir: Path) -> sqlite3.Connection:
    db_path = tree_dir / "tree.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.create_function("NORM_RU", 1, _norm_ru)
    key = str(db_path.resolve())
    if key not in _INITIALIZED_DBS:
        _init_tree_schema(conn)
        _INITIALIZED_DBS.add(key)
    return conn


def _init_tree_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS persons (
            xref TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            given_name TEXT,
            surname TEXT,
            maiden_surname TEXT,
            sex TEXT,
            birth_date TEXT,
            birth_year INTEGER,
            birth_place TEXT,
            death_date TEXT,
            death_year INTEGER,
            death_place TEXT,
            burial_place TEXT,
            occupation TEXT,
            notes TEXT,
            is_living INTEGER NOT NULL DEFAULT 1,
            father_xref TEXT,
            mother_xref TEXT,
            famc_json TEXT,
            fams_json TEXT
        );

        CREATE TABLE IF NOT EXISTS families (
            xref TEXT PRIMARY KEY,
            husb_xref TEXT,
            wife_xref TEXT,
            marr_date TEXT,
            marr_place TEXT,
            children_json TEXT
        );

        CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY,
            person_xref TEXT NOT NULL,
            title TEXT NOT NULL,
            artifact_type TEXT NOT NULL,
            source_url TEXT,
            file_rel_path TEXT,
            status TEXT NOT NULL DEFAULT 'single-source',
            notes TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS search_log (
            id TEXT PRIMARY KEY,
            person_xref TEXT NOT NULL,
            source_name TEXT NOT NULL,
            query_text TEXT,
            outcome TEXT NOT NULL,
            notes TEXT,
            checked_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_runs (
            id TEXT PRIMARY KEY,
            person_xref TEXT NOT NULL,
            cli_command TEXT NOT NULL,
            prompt_text TEXT NOT NULL,
            status TEXT NOT NULL,
            log_file TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            exit_code INTEGER
        );

        CREATE TABLE IF NOT EXISTS tree_todos (
            id TEXT PRIMARY KEY,
            person_xref TEXT NOT NULL,
            fact_type TEXT NOT NULL DEFAULT 'fact',
            text TEXT NOT NULL,
            source_ref TEXT,
            source_url TEXT,
            confidence TEXT NOT NULL DEFAULT 'single-source',
            is_done INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            done_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_persons_name ON persons(full_name);
        CREATE INDEX IF NOT EXISTS idx_artifacts_person ON artifacts(person_xref);
        CREATE INDEX IF NOT EXISTS idx_search_log_person ON search_log(person_xref);
        CREATE INDEX IF NOT EXISTS idx_tree_todos_person ON tree_todos(person_xref);

        CREATE TABLE IF NOT EXISTS person_links (
            id TEXT PRIMARY KEY,
            person_xref TEXT NOT NULL,
            related_xref TEXT NOT NULL,
            relation_type TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_person_links_p ON person_links(person_xref);
        """
    )
    existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(persons)").fetchall()}
    extra_cols = [
        ("patronymic", "TEXT"),
        ("residence_place", "TEXT"),
        ("marriage_date", "TEXT"),
        ("spouse_name", "TEXT"),
        ("religion_ethnicity", "TEXT"),
        ("media_json", "TEXT"),
    ]
    for col_name, col_type in extra_cols:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE persons ADD COLUMN {col_name} {col_type}")
    log_cols = {r[1] for r in conn.execute("PRAGMA table_info(search_log)").fetchall()}
    if "source_url" not in log_cols:
        conn.execute("ALTER TABLE search_log ADD COLUMN source_url TEXT")
    if "run_id" not in log_cols:
        conn.execute("ALTER TABLE search_log ADD COLUMN run_id TEXT DEFAULT ''")
    td_cols = {r[1] for r in conn.execute("PRAGMA table_info(tree_todos)").fetchall()}
    if "run_id" not in td_cols:
        conn.execute("ALTER TABLE tree_todos ADD COLUMN run_id TEXT DEFAULT ''")
    art_cols = {r[1] for r in conn.execute("PRAGMA table_info(artifacts)").fetchall()}
    if "ocr_text" not in art_cols:
        conn.execute("ALTER TABLE artifacts ADD COLUMN ocr_text TEXT")
    if "group_id" not in art_cols:
        conn.execute("ALTER TABLE artifacts ADD COLUMN group_id TEXT DEFAULT ''")
    if "group_title" not in art_cols:
        conn.execute("ALTER TABLE artifacts ADD COLUMN group_title TEXT DEFAULT ''")
    if "page_num" not in art_cols:
        conn.execute("ALTER TABLE artifacts ADD COLUMN page_num INTEGER DEFAULT 0")
    conn.commit()


def _populate_tree_db(conn: sqlite3.Connection, persons: List[ParsedPerson], families: List[ParsedFamily]) -> None:
    conn.execute("DELETE FROM persons")
    conn.execute("DELETE FROM families")
    conn.executemany(
        """
        INSERT INTO persons (
            xref, full_name, given_name, surname, maiden_surname, sex,
            birth_date, birth_year, birth_place, death_date, death_year,
            death_place, burial_place, occupation, notes, is_living,
            father_xref, mother_xref, famc_json, fams_json, media_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                p.xref,
                p.full_name,
                p.given_name,
                p.surname,
                p.maiden_surname,
                p.sex,
                p.birth_date,
                p.birth_year,
                p.birth_place,
                p.death_date,
                p.death_year,
                p.death_place,
                p.burial_place,
                p.occupation,
                p.notes,
                1 if p.is_living else 0,
                p.father_xref,
                p.mother_xref,
                json.dumps(p.famc, ensure_ascii=False),
                json.dumps(p.fams, ensure_ascii=False),
                json.dumps(p.media, ensure_ascii=False),
            )
            for p in persons
        ],
    )
    conn.executemany(
        """
        INSERT INTO families (xref, husb_xref, wife_xref, marr_date, marr_place, children_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                f.xref,
                f.husb_xref,
                f.wife_xref,
                f.marr_date,
                f.marr_place,
                json.dumps(f.children, ensure_ascii=False),
            )
            for f in families
        ],
    )
    conn.commit()


def list_trees() -> List[Dict[str, Any]]:
    items = _load_trees_index()
    return [it for it in items if (TREES_DIR / it["id"]).exists()]


def create_tree_from_gedcom(display_name: str, filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    ensure_dirs()
    persons, families = parse_gedcom_bytes(raw_bytes)
    tree_id = f"{_slugify(display_name or Path(filename).stem)}_{uuid.uuid4().hex[:6]}"
    tdir = TREES_DIR / tree_id
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "cases").mkdir(exist_ok=True)
    (tdir / "source.ged").write_bytes(raw_bytes)

    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        _populate_tree_db(conn, persons, families)
    finally:
        conn.close()

    parents_with_children = set()
    for p in persons:
        if p.father_xref:
            parents_with_children.add(p.father_xref)
        if p.mother_xref:
            parents_with_children.add(p.mother_xref)
    living_count = sum(1 for p in persons if p.is_living)
    brick_walls = sum(
        1
        for p in persons
        if not p.is_living
        and p.xref in parents_with_children
        and (not p.father_xref or not p.mother_xref)
    )
    meta = {
        "id": tree_id,
        "name": (display_name or Path(filename).stem).strip(),
        "source_filename": filename,
        "person_count": len(persons),
        "family_count": len(families),
        "living_count": living_count,
        "brick_wall_count": brick_walls,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    items = _load_trees_index()
    items.insert(0, meta)
    _save_trees_index(items)
    return meta


def update_tree_gedcom(tree_id: str, filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    backup_info = create_data_backup(reason="pre_gedcom_update")
    persons, families = parse_gedcom_bytes(raw_bytes)
    (tdir / "source.ged").write_bytes(raw_bytes)

    cases_root = tdir / "cases"
    new_xrefs = {p.xref for p in persons}

    # Build lookup index of new persons for safe fallback remapping if any GEDCOM XREF changed
    new_by_sig: Dict[tuple, List[str]] = {}
    for p in persons:
        sig1 = (_norm_ru(p.full_name), p.birth_year)
        new_by_sig.setdefault(sig1, []).append(p.xref)
        if p.surname and p.given_name:
            sig2 = (_norm_ru(p.surname), _norm_ru(p.given_name), p.birth_year)
            new_by_sig.setdefault(sig2, []).append(p.xref)

    preserved_cases = 0
    remapped_cases = 0
    orphaned_cases = 0

    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        old_persons = {
            r["xref"]: dict(r)
            for r in conn.execute("SELECT xref, full_name, surname, given_name, birth_year FROM persons").fetchall()
        }
        # Collect all old XREFs that have any saved research (artifacts, logs, runs, or case folder with reports)
        researched_old: set = set()
        for tbl in ("artifacts", "search_log", "agent_runs", "tree_todos"):
            for r in conn.execute(f"SELECT DISTINCT person_xref FROM {tbl}").fetchall():
                if r[0]:
                    researched_old.add(r[0])
        if cases_root.exists():
            safe_to_old = {re.sub(r"[^a-zA-Z0-9_-]", "", x): x for x in old_persons}
            for child in cases_root.iterdir():
                if child.is_dir() and child.name in safe_to_old:
                    researched_old.add(safe_to_old[child.name])

        # Compute XREF remap for any researched person whose XREF disappeared in the new GEDCOM
        remap: Dict[str, str] = {}
        for ox in researched_old:
            if ox in new_xrefs:
                preserved_cases += 1
                continue
            op = old_persons.get(ox)
            matched_nx = None
            if op:
                cands = new_by_sig.get((_norm_ru(op.get("full_name")), op.get("birth_year")), [])
                if len(cands) == 1:
                    matched_nx = cands[0]
                elif op.get("surname") and op.get("given_name"):
                    cands2 = new_by_sig.get(
                        (_norm_ru(op.get("surname")), _norm_ru(op.get("given_name")), op.get("birth_year")), []
                    )
                    if len(cands2) == 1:
                        matched_nx = cands2[0]
            if matched_nx:
                remap[ox] = matched_nx
                remapped_cases += 1
            else:
                orphaned_cases += 1

        _populate_tree_db(conn, persons, families)

        # Apply remapping to DB tables + case folders + anchors.json
        for ox, nx in remap.items():
            for tbl in ("artifacts", "search_log", "agent_runs", "tree_todos"):
                conn.execute(f"UPDATE {tbl} SET person_xref = ? WHERE person_xref = ?", (nx, ox))
            old_safe = re.sub(r"[^a-zA-Z0-9_-]", "", ox)
            new_safe = re.sub(r"[^a-zA-Z0-9_-]", "", nx)
            old_dir = cases_root / old_safe
            new_dir = cases_root / new_safe
            if old_dir.is_dir() and old_safe != new_safe and not new_dir.exists():
                old_dir.rename(new_dir)
                # Update log_file paths in agent_runs for the renamed folder
                for r in conn.execute("SELECT id, log_file FROM agent_runs WHERE person_xref = ?", (nx,)).fetchall():
                    if r["log_file"] and old_safe in r["log_file"]:
                        conn.execute(
                            "UPDATE agent_runs SET log_file = ? WHERE id = ?",
                            (r["log_file"].replace(str(old_dir), str(new_dir)), r["id"]),
                        )
        conn.commit()
    finally:
        conn.close()

    # Remap anchors.json if husband/wife XREF changed
    anc = _load_tree_anchors_file(tdir)
    if anc:
        changed = False
        for k in ("husband_xref", "wife_xref"):
            if anc.get(k) in remap:
                anc[k] = remap[anc[k]]
                changed = True
        if changed:
            _save_tree_anchors_file(tdir, anc)

    parents_with_children = set()
    for p in persons:
        if p.father_xref:
            parents_with_children.add(p.father_xref)
        if p.mother_xref:
            parents_with_children.add(p.mother_xref)
    living_count = sum(1 for p in persons if p.is_living)
    brick_walls = sum(
        1
        for p in persons
        if not p.is_living
        and p.xref in parents_with_children
        and (not p.father_xref or not p.mother_xref)
    )
    items = _load_trees_index()
    updated = None
    for it in items:
        if it["id"] == tree_id:
            it["source_filename"] = filename
            it["person_count"] = len(persons)
            it["family_count"] = len(families)
            it["living_count"] = living_count
            it["brick_wall_count"] = brick_walls
            it["updated_at"] = datetime.now().isoformat(timespec="seconds")
            updated = it
            break
    _save_trees_index(items)
    if not updated:
        raise FileNotFoundError(tree_id)
    return {
        **updated,
        "reimport_stats": {
            "preserved_cases": preserved_cases,
            "remapped_cases": remapped_cases,
            "orphaned_cases": orphaned_cases,
            "backup_file": backup_info.get("filename", ""),
        },
    }


def rename_tree(tree_id: str, new_name: str) -> Dict[str, Any]:
    get_tree_dir(tree_id)
    items = _load_trees_index()
    for it in items:
        if it["id"] == tree_id:
            it["name"] = new_name.strip() or it["name"]
            it["updated_at"] = datetime.now().isoformat(timespec="seconds")
            _save_trees_index(items)
            return it
    raise FileNotFoundError(tree_id)


def delete_tree(tree_id: str) -> None:
    tdir = get_tree_dir(tree_id)
    shutil.rmtree(tdir, ignore_errors=True)
    items = [it for it in _load_trees_index() if it["id"] != tree_id]
    _save_trees_index(items)


def search_persons(
    tree_id: str,
    query: str = "",
    filter_mode: str = "all",
    include_living: bool = False,
    limit: int = 120,
    offset: int = 0,
) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        where = ["1=1"]
        params: List[Any] = []
        if not include_living:
            where.append("p.is_living = 0")
        if query.strip():
            q = f"%{_norm_ru(query.strip())}%"
            where.append(
                "(NORM_RU(p.full_name) LIKE ? OR NORM_RU(p.surname) LIKE ? OR NORM_RU(p.maiden_surname) LIKE ? OR NORM_RU(p.birth_place) LIKE ? OR NORM_RU(p.death_place) LIKE ? OR NORM_RU(p.notes) LIKE ?)"
            )
            params.extend([q, q, q, q, q, q])
        if filter_mode == "brick_walls":
            where.append(
                "(EXISTS (SELECT 1 FROM persons c WHERE c.father_xref = p.xref OR c.mother_xref = p.xref) "
                "AND (p.father_xref IS NULL OR p.mother_xref IS NULL))"
            )
        elif filter_mode == "no_parents":
            where.append("(p.father_xref IS NULL AND p.mother_xref IS NULL)")
        elif filter_mode == "no_birth_place":
            where.append("COALESCE(p.birth_place, '') = ''")
        elif filter_mode == "with_artifacts":
            where.append("EXISTS (SELECT 1 FROM artifacts a WHERE a.person_xref = p.xref)")

        direct_info = compute_direct_ancestor_sets(tree_id)
        h_anc = direct_info["husband_anc"]
        w_anc = direct_info["wife_anc"]
        anchors = direct_info["anchors"]
        h_short = ((anchors.get("husband") or {}).get("surname") or "М").strip()
        w_short = ((anchors.get("wife") or {}).get("maiden_surname") or (anchors.get("wife") or {}).get("surname") or "Ж").strip()

        if filter_mode == "direct_all":
            direct_ids = sorted(set(h_anc.keys()) | set(w_anc.keys()))
            if direct_ids:
                where.append(f"p.xref IN ({','.join('?' for _ in direct_ids)})")
                params.extend(direct_ids)
            else:
                where.append("1=0")
        elif filter_mode == "direct_husband":
            direct_ids = sorted(h_anc.keys())
            if direct_ids:
                where.append(f"p.xref IN ({','.join('?' for _ in direct_ids)})")
                params.extend(direct_ids)
            else:
                where.append("1=0")
        elif filter_mode == "direct_wife":
            direct_ids = sorted(w_anc.keys())
            if direct_ids:
                where.append(f"p.xref IN ({','.join('?' for _ in direct_ids)})")
                params.extend(direct_ids)
            else:
                where.append("1=0")

        # Detect persons who already have saved agent reports on disk
        researched_safe_ids = set()
        cases_root = tdir / "cases"
        if cases_root.exists():
            for child in cases_root.iterdir():
                if child.is_dir() and (
                    (child / "report.html").is_file() or (child / "final-report.md").is_file()
                ):
                    researched_safe_ids.add(child.name)

        if filter_mode == "researched":
            if researched_safe_ids:
                placeholders = ",".join("?" for _ in researched_safe_ids)
                where.append(
                    f"(REPLACE(p.xref, '@', '') IN ({placeholders}) "
                    "OR EXISTS (SELECT 1 FROM agent_runs r WHERE r.person_xref = p.xref AND r.status = 'completed') "
                    "OR EXISTS (SELECT 1 FROM artifacts a WHERE a.person_xref = p.xref))"
                )
                params.extend(sorted(researched_safe_ids))
            else:
                where.append(
                    "(EXISTS (SELECT 1 FROM agent_runs r WHERE r.person_xref = p.xref AND r.status = 'completed') "
                    "OR EXISTS (SELECT 1 FROM artifacts a WHERE a.person_xref = p.xref))"
                )

        where_sql = " AND ".join(where)
        total = conn.execute(f"SELECT COUNT(*) FROM persons p WHERE {where_sql}", params).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT p.*,
                (SELECT COUNT(*) FROM artifacts a WHERE a.person_xref = p.xref) AS artifact_count,
                (SELECT COUNT(*) FROM search_log s WHERE s.person_xref = p.xref) AS search_count,
                (SELECT COUNT(*) FROM tree_todos t WHERE t.person_xref = p.xref AND t.is_done = 0) AS todo_open_count,
                (SELECT MAX(finished_at) FROM agent_runs r WHERE r.person_xref = p.xref AND r.status = 'completed') AS last_run_at,
                EXISTS (SELECT 1 FROM persons c WHERE c.father_xref = p.xref OR c.mother_xref = p.xref) AS has_descendants
            FROM persons p
            WHERE {where_sql}
            ORDER BY (p.birth_year IS NULL), p.birth_year ASC, p.full_name ASC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            safe_x = re.sub(r"[^a-zA-Z0-9_-]", "", d["xref"].strip("@")) or "unknown"
            d["has_agent_report"] = safe_x in researched_safe_ids
            d["is_researched"] = bool(d["has_agent_report"] or d.get("last_run_at") or d.get("artifact_count", 0) > 0)
            d["is_brick_wall"] = bool(d.get("has_descendants") and (not d.get("father_xref") or not d.get("mother_xref")))
            gh = h_anc.get(d["xref"])
            gw = w_anc.get(d["xref"])
            _lang = load_config().get("language", "uk")
            _en = _lang == "en"
            if gh is not None and gw is not None:
                d["direct_line"] = "both"
                d["direct_gen_h"] = gh
                d["direct_gen_w"] = gw
                d["direct_label"] = "★ Both lines" if _en else "★ Спільний прямий"
                d["direct_tooltip"] = (
                    f"Direct ancestor of both lines ({h_short}: gen {gh}, {w_short}: gen {gw})"
                    if _en
                    else f"Прямий предок обох ліній ({h_short}: {gh} пок., {w_short}: {gw} пок.)"
                )
            elif gh is not None:
                d["direct_line"] = "husband"
                d["direct_gen_h"] = gh
                d["direct_gen_w"] = None
                gen_s = f"g{gh}" if _en else f"{gh}п"
                d["direct_label"] = f"★ {h_short}" if gh == 0 else f"★ {h_short} · {gen_s}"
                d["direct_tooltip"] = (
                    (f"Anchor (husband): {(anchors.get('husband') or {}).get('full_name', '')}" if gh == 0
                     else f"Direct ancestor on husband's line ({(anchors.get('husband') or {}).get('full_name', '')}), gen {gh}")
                    if _en
                    else (f"Основна особа (чоловік): {(anchors.get('husband') or {}).get('full_name', '')}" if gh == 0
                          else f"Прямий предок за лінією чоловіка ({(anchors.get('husband') or {}).get('full_name', '')}), покоління {gh}")
                )
            elif gw is not None:
                d["direct_line"] = "wife"
                d["direct_gen_h"] = None
                d["direct_gen_w"] = gw
                gen_s = f"g{gw}" if _en else f"{gw}п"
                d["direct_label"] = f"★ {w_short}" if gw == 0 else f"★ {w_short} · {gen_s}"
                d["direct_tooltip"] = (
                    (f"Anchor (wife): {(anchors.get('wife') or {}).get('full_name', '')}" if gw == 0
                     else f"Direct ancestor on wife's line ({(anchors.get('wife') or {}).get('full_name', '')}), gen {gw}")
                    if _en
                    else (f"Основна особа (дружина): {(anchors.get('wife') or {}).get('full_name', '')}" if gw == 0
                          else f"Прямий предок за лінією дружини ({(anchors.get('wife') or {}).get('full_name', '')}), покоління {gw}")
                )
            else:
                d["direct_line"] = ""
                d["direct_gen_h"] = None
                d["direct_gen_w"] = None
                d["direct_label"] = ""
                d["direct_tooltip"] = ""
            items.append(d)
        return {"total": total, "items": items, "anchors": anchors}
    finally:
        conn.close()


def _matches_surname_filter(person: Dict[str, Any], norm_filter: str) -> bool:
    if not norm_filter:
        return True
    # Match root/prefix (e.g. 'чиненов' matches 'Чинёнов', 'Чинёнова', 'Щипанова (Чинёнова)')
    stem = norm_filter
    for suf in ("ова", "ева", "ина", "ская", "цкая", "ский", "цкий", "ов", "ев", "ин", "ая", "ый", "ий", "а", "я"):
        if len(stem) > len(suf) + 3 and stem.endswith(suf):
            stem = stem[: -len(suf)]
            break
    haystack = " ".join(
        [
            _norm_ru(person.get("full_name")),
            _norm_ru(person.get("surname")),
            _norm_ru(person.get("maiden_surname")),
        ]
    )
    return norm_filter in haystack or (len(stem) >= 4 and stem in haystack)


def get_ancestor_lineage(
    tree_id: str,
    person_xref: str,
    generations: int = 1,
    surname_filter: str = "",
    hide_living: bool = True,
) -> List[Dict[str, Any]]:
    """Walk upward N generations (0=root, 1=parents, 2=grandparents...) optionally pruned to a surname branch."""
    tdir = get_tree_dir(tree_id)
    max_gen = max(0, min(int(generations), 8))
    norm_surn = _norm_ru(surname_filter.strip())

    conn = _connect_tree_db(tdir)
    try:
        def fetch(xref: str) -> Optional[Dict[str, Any]]:
            r = conn.execute("SELECT * FROM persons WHERE xref = ?", (xref,)).fetchone()
            return dict(r) if r else None

        root = fetch(person_xref)
        if not root:
            raise FileNotFoundError(person_xref)

        result: List[Dict[str, Any]] = []
        visited = {person_xref}
        # Queue items: (person_dict, gen, relation_label)
        q = deque([(root, 0, "Исходная персона")])

        while q:
            cur, gen, role = q.popleft()
            if not (hide_living and cur.get("is_living") and gen > 0):
                item = dict(cur)
                item["generation"] = gen
                item["relation_label"] = role
                item["name_variants"] = generate_name_variants(
                    cur.get("surname") or "", cur.get("maiden_surname") or ""
                )
                result.append(item)

            if gen >= max_gen:
                continue

            next_gen = gen + 1
            for parent_xref, side_label in (
                (cur.get("father_xref"), "отец"),
                (cur.get("mother_xref"), "мать"),
            ):
                if not parent_xref or parent_xref in visited:
                    continue
                parent = fetch(parent_xref)
                if not parent:
                    continue
                if norm_surn and not _matches_surname_filter(parent, norm_surn):
                    # Also allow traversing through a parent if THEIR parent matches the surname
                    # (e.g. undated father without surname in GEDCOM, like 'Пётр (?)')
                    has_matching_ancestor = False
                    if not (parent.get("surname") or "").strip():
                        has_matching_ancestor = True
                    else:
                        for gp_xref in (parent.get("father_xref"), parent.get("mother_xref")):
                            if gp_xref:
                                gp = fetch(gp_xref)
                                if gp and _matches_surname_filter(gp, norm_surn):
                                    has_matching_ancestor = True
                                    break
                    if not has_matching_ancestor:
                        continue
                visited.add(parent_xref)
                q.append((parent, next_gen, f"Колено {next_gen} ({side_label} → {cur['full_name']})"))

        return result
    finally:
        conn.close()


def get_person_detail(tree_id: str, person_xref: str) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    try:
        ingest_case_summary(tree_id, person_xref)
        sync_artifact_ocr_files(tree_id, person_xref)
    except Exception:
        pass
    conn = _connect_tree_db(tdir)
    try:
        row = conn.execute("SELECT * FROM persons WHERE xref = ?", (person_xref,)).fetchone()
        if not row:
            raise FileNotFoundError(f"Person not found: {person_xref}")
        person = dict(row)
        try:
            person["media"] = json.loads(person.get("media_json") or "[]")
        except Exception:
            person["media"] = []

        def _fetch_brief(xref: Optional[str]) -> Optional[Dict[str, Any]]:
            if not xref:
                return None
            r = conn.execute(
                "SELECT xref, full_name, sex, birth_date, birth_year, birth_place, residence_place, death_date, death_year, death_place, notes, is_living FROM persons WHERE xref = ?",
                (xref,),
            ).fetchone()
            return dict(r) if r else None

        father = _fetch_brief(person.get("father_xref"))
        mother = _fetch_brief(person.get("mother_xref"))

        fams_ids = json.loads(person.get("fams_json") or "[]")
        spouses: List[Dict[str, Any]] = []
        children: List[Dict[str, Any]] = []
        seen_children = set()
        for fx in fams_ids:
            frow = conn.execute("SELECT * FROM families WHERE xref = ?", (fx,)).fetchone()
            if not frow:
                continue
            other = frow["wife_xref"] if frow["husb_xref"] == person_xref else frow["husb_xref"]
            sp = _fetch_brief(other)
            if sp:
                sp["marr_date"] = frow["marr_date"]
                sp["marr_place"] = frow["marr_place"]
                spouses.append(sp)
            for cx in json.loads(frow["children_json"] or "[]"):
                if cx not in seen_children:
                    seen_children.add(cx)
                    ch = _fetch_brief(cx)
                    if ch:
                        children.append(ch)

        siblings: List[Dict[str, Any]] = []
        standalone_links: List[Dict[str, Any]] = []
        seen_spouses = {s["xref"] for s in spouses}
        seen_siblings = set()
        link_rows = conn.execute(
            "SELECT * FROM person_links WHERE person_xref = ? ORDER BY created_at ASC",
            (person_xref,),
        ).fetchall()
        for lr in link_rows:
            rx = lr["related_xref"]
            rtype = lr["relation_type"]
            rel = _fetch_brief(rx)
            if not rel:
                continue
            standalone_links.append({
                "id": lr["id"],
                "related_xref": rx,
                "relation_type": rtype,
                "full_name": rel["full_name"],
                "birth_year": rel.get("birth_year"),
            })
            if rtype == "father" and not father:
                father = rel
            elif rtype == "mother" and not mother:
                mother = rel
            elif rtype == "spouse" and rx not in seen_spouses:
                seen_spouses.add(rx)
                spouses.append(rel)
            elif rtype == "child" and rx not in seen_children:
                seen_children.add(rx)
                children.append(rel)
            elif rtype == "sibling" and rx not in seen_siblings:
                seen_siblings.add(rx)
                siblings.append(rel)

        linked_relatives_todos: List[Dict[str, Any]] = []
        if tree_id == STANDALONE_TREE_ID and standalone_links:
            rel_map = {sl["related_xref"]: (sl["full_name"], sl["relation_type"]) for sl in standalone_links}
            for rx, (rname, rtype) in rel_map.items():
                rtodos = conn.execute(
                    "SELECT fact_type, text, source_ref FROM tree_todos WHERE person_xref = ? ORDER BY created_at DESC LIMIT 8",
                    (rx,),
                ).fetchall()
                for rt in rtodos:
                    linked_relatives_todos.append({
                        "related_xref": rx,
                        "related_name": rname,
                        "relation_type": rtype,
                        "fact_type": rt["fact_type"],
                        "text": rt["text"],
                        "source_ref": rt["source_ref"] or "",
                    })

        artifacts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM artifacts WHERE person_xref = ? ORDER BY created_at DESC",
                (person_xref,),
            ).fetchall()
        ]
        search_logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM search_log WHERE person_xref = ? ORDER BY checked_at DESC",
                (person_xref,),
            ).fetchall()
        ]
        tree_todos = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM tree_todos WHERE person_xref = ? ORDER BY is_done ASC, created_at DESC",
                (person_xref,),
            ).fetchall()
        ]
        agent_runs = [
            dict(r)
            for r in conn.execute(
                "SELECT id, person_xref, status, started_at, finished_at, exit_code FROM agent_runs WHERE person_xref = ? ORDER BY started_at DESC LIMIT 15",
                (person_xref,),
            ).fetchall()
        ]

        cdir = get_case_dir(tree_id, person_xref)
        case_files = list_case_files(cdir)

        lang = load_config().get("language", "uk")
        is_en = lang == "en"
        brick_wall_flags = []
        if children:
            if not father:
                brick_wall_flags.append("brick wall: missing father" if is_en else "тупик: немає батька")
            if not mother:
                brick_wall_flags.append("brick wall: missing mother" if is_en else "тупик: немає матері")
        if not person.get("birth_place"):
            brick_wall_flags.append("unknown birth place" if is_en else "невідоме місце народження")
        if not person.get("birth_date"):
            brick_wall_flags.append("unknown birth date" if is_en else "невідома дата народження")

        rep_html = cdir / "report.html"
        rep_md = cdir / "final-report.md"
        report_mtimes = [
            datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")
            for f in (rep_html, rep_md)
            if f.is_file()
        ]
        completed_runs = [r for r in agent_runs if r.get("status") == "completed"]
        latest_diff_run_id = completed_runs[0]["id"] if len(completed_runs) >= 2 else ""
        new_todos_count = 0
        new_logs_count = 0
        for td in tree_todos:
            is_new = bool(latest_diff_run_id and (td.get("run_id") or "") == latest_diff_run_id)
            td["is_new"] = is_new
            if is_new:
                new_todos_count += 1
        for sl in search_logs:
            is_new = bool(latest_diff_run_id and (sl.get("run_id") or "") == latest_diff_run_id)
            sl["is_new"] = is_new
            if is_new:
                new_logs_count += 1

        completed_times = [r["finished_at"] for r in completed_runs if r.get("finished_at")]
        all_times = sorted(report_mtimes + completed_times)
        case_summary = {
            "is_researched": bool(rep_html.is_file() or rep_md.is_file() or completed_times or artifacts),
            "agent_report_html": "report.html" if rep_html.is_file() else "",
            "agent_report_md": "final-report.md" if rep_md.is_file() else "",
            "requests_count": sum(1 for f in case_files if f["rel_path"].startswith("requests/")),
            "last_checked_at": all_times[-1] if all_times else "",
            "completed_runs_count": len(completed_runs),
            "new_todos_count": new_todos_count,
            "new_logs_count": new_logs_count,
        }

        return {
            "person": person,
            "father": father,
            "mother": mother,
            "spouses": spouses,
            "children": children,
            "siblings": siblings,
            "standalone_links": standalone_links,
            "linked_relatives_todos": linked_relatives_todos,
            "name_variants": generate_name_variants(
                person.get("surname") or "", person.get("maiden_surname") or ""
            ),
            "brick_wall_flags": brick_wall_flags,
            "artifacts": artifacts,
            "search_logs": search_logs,
            "tree_todos": tree_todos,
            "agent_runs": agent_runs,
            "case_files": case_files,
            "case_summary": case_summary,
        }
    finally:
        conn.close()


def add_artifact(
    tree_id: str,
    person_xref: str,
    title: str,
    artifact_type: str,
    source_url: str,
    status: str,
    notes: str,
    file_rel_path: str = "",
    group_id: str = "",
    group_title: str = "",
    page_num: int = 0,
) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    art = {
        "id": f"art_{uuid.uuid4().hex[:8]}",
        "person_xref": person_xref,
        "title": title.strip() or "Без назви",
        "artifact_type": artifact_type or "document",
        "source_url": source_url.strip(),
        "file_rel_path": file_rel_path,
        "status": status or "single-source",
        "notes": notes.strip(),
        "group_id": (group_id or "").strip(),
        "group_title": (group_title or "").strip(),
        "page_num": int(page_num or 0),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    conn = _connect_tree_db(tdir)
    try:
        conn.execute(
            """
            INSERT INTO artifacts (id, person_xref, title, artifact_type, source_url, file_rel_path, status, notes, group_id, group_title, page_num, created_at)
            VALUES (:id, :person_xref, :title, :artifact_type, :source_url, :file_rel_path, :status, :notes, :group_id, :group_title, :page_num, :created_at)
            """,
            art,
        )
        conn.commit()
    finally:
        conn.close()
    return art


def delete_artifact(tree_id: str, artifact_id: str) -> None:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        conn.execute("DELETE FROM artifacts WHERE id = ?", (artifact_id,))
        conn.commit()
    finally:
        conn.close()


def delete_artifact_group(tree_id: str, group_id: str) -> int:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        cur = conn.execute("DELETE FROM artifacts WHERE group_id = ?", (group_id,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def add_search_log(
    tree_id: str,
    person_xref: str,
    source_name: str,
    query_text: str,
    outcome: str,
    notes: str,
) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    entry = {
        "id": f"log_{uuid.uuid4().hex[:8]}",
        "person_xref": person_xref,
        "source_name": source_name.strip() or "Источник",
        "query_text": query_text.strip(),
        "outcome": outcome or "checked",
        "notes": notes.strip(),
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    conn = _connect_tree_db(tdir)
    try:
        conn.execute(
            """
            INSERT INTO search_log (id, person_xref, source_name, query_text, outcome, notes, checked_at)
            VALUES (:id, :person_xref, :source_name, :query_text, :outcome, :notes, :checked_at)
            """,
            entry,
        )
        conn.commit()
    finally:
        conn.close()
    return entry


def record_agent_run(tree_id: str, run: Dict[str, Any]) -> None:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        conn.execute(
            """
            INSERT INTO agent_runs (id, person_xref, cli_command, prompt_text, status, log_file, started_at, finished_at, exit_code)
            VALUES (:id, :person_xref, :cli_command, :prompt_text, :status, :log_file, :started_at, :finished_at, :exit_code)
            """,
            run,
        )
        conn.commit()
    finally:
        conn.close()


def update_agent_run(tree_id: str, run_id: str, status: str, exit_code: Optional[int]) -> None:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        cur = conn.execute("SELECT status FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
        if cur and cur["status"] == "stopped" and status != "stopped":
            return
        conn.execute(
            "UPDATE agent_runs SET status = ?, finished_at = ?, exit_code = ? WHERE id = ?",
            (status, datetime.now().isoformat(timespec="seconds"), exit_code, run_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_agent_run(tree_id: str, run_id: str) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            raise FileNotFoundError(run_id)
        return dict(row)
    finally:
        conn.close()


# ---------------- Standalone Persons (Isolated from GEDCOM Trees) ----------------

def _extract_year_simple(date_str: str) -> Optional[int]:
    m = re.search(r"\b(1[5-9]\d{2}|20[0-2]\d)\b", date_str or "")
    return int(m.group(1)) if m else None


def _build_standalone_full_name(surname: str, maiden: str, given: str, patronymic: str) -> str:
    gp = " ".join(x for x in (given.strip(), patronymic.strip()) if x)
    s = surname.strip()
    m = maiden.strip()
    if s and m and m.lower() != s.lower():
        s_part = f"{s} ({m})"
    else:
        s_part = s or m
    return " ".join(x for x in (gp, s_part) if x).strip() or "(без имени)"


def list_standalone_persons(query: str = "") -> List[Dict[str, Any]]:
    sdir = ensure_standalone_workspace()
    conn = _connect_tree_db(sdir)
    try:
        where = ["1=1"]
        params: List[Any] = []
        if query.strip():
            q = f"%{_norm_ru(query.strip())}%"
            where.append(
                "(NORM_RU(full_name) LIKE ? OR NORM_RU(surname) LIKE ? OR NORM_RU(maiden_surname) LIKE ? "
                "OR NORM_RU(birth_place) LIKE ? OR NORM_RU(residence_place) LIKE ? OR NORM_RU(death_place) LIKE ? OR NORM_RU(notes) LIKE ?)"
            )
            params.extend([q] * 7)

        researched_safe_ids = set()
        cases_root = sdir / "cases"
        if cases_root.exists():
            for child in cases_root.iterdir():
                if child.is_dir() and ((child / "report.html").is_file() or (child / "final-report.md").is_file()):
                    researched_safe_ids.add(child.name)

        rows = conn.execute(
            f"""
            SELECT p.*,
                (SELECT COUNT(*) FROM artifacts a WHERE a.person_xref = p.xref) AS artifact_count,
                (SELECT MAX(finished_at) FROM agent_runs r WHERE r.person_xref = p.xref AND r.status = 'completed') AS last_run_at
            FROM persons p
            WHERE {' AND '.join(where)}
            ORDER BY p.rowid DESC
            """,
            params,
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            safe_x = re.sub(r"[^a-zA-Z0-9_-]", "", d["xref"].strip("@")) or "unknown"
            d["has_agent_report"] = safe_x in researched_safe_ids
            d["is_researched"] = bool(d["has_agent_report"] or d.get("last_run_at") or d.get("artifact_count", 0) > 0)
            items.append(d)
        return items
    finally:
        conn.close()


def create_standalone_person(data: Dict[str, Any]) -> Dict[str, Any]:
    sdir = ensure_standalone_workspace()
    xref = f"@S{uuid.uuid4().hex[:6].upper()}@"
    surname = (data.get("surname") or "").strip()
    maiden = (data.get("maiden_surname") or "").strip()
    given = (data.get("given_name") or "").strip()
    patronymic = (data.get("patronymic") or "").strip()
    given_combined = " ".join(x for x in (given, patronymic) if x)
    full_name = _build_standalone_full_name(surname, maiden, given, patronymic)
    birth_date = (data.get("birth_date") or "").strip()
    death_date = (data.get("death_date") or "").strip()

    conn = _connect_tree_db(sdir)
    try:
        conn.execute(
            """
            INSERT INTO persons (
                xref, full_name, given_name, surname, maiden_surname, patronymic, sex,
                birth_date, birth_year, birth_place, residence_place,
                marriage_date, spouse_name, death_date, death_year, death_place,
                burial_place, occupation, religion_ethnicity, notes, is_living,
                father_xref, mother_xref, famc_json, fams_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, '[]', '[]')
            """,
            (
                xref,
                full_name,
                given_combined,
                surname,
                maiden,
                patronymic,
                (data.get("sex") or "").strip()[:1].upper(),
                birth_date,
                _extract_year_simple(birth_date),
                (data.get("birth_place") or "").strip(),
                (data.get("residence_place") or "").strip(),
                (data.get("marriage_date") or "").strip(),
                (data.get("spouse_name") or "").strip(),
                death_date,
                _extract_year_simple(death_date),
                (data.get("death_place") or "").strip(),
                "",
                "",
                (data.get("religion_ethnicity") or "").strip(),
                (data.get("notes") or "").strip(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_person_detail(STANDALONE_TREE_ID, xref)["person"]


def update_standalone_person(person_xref: str, data: Dict[str, Any]) -> Dict[str, Any]:
    sdir = ensure_standalone_workspace()
    surname = (data.get("surname") or "").strip()
    maiden = (data.get("maiden_surname") or "").strip()
    given = (data.get("given_name") or "").strip()
    patronymic = (data.get("patronymic") or "").strip()
    given_combined = " ".join(x for x in (given, patronymic) if x)
    full_name = _build_standalone_full_name(surname, maiden, given, patronymic)
    birth_date = (data.get("birth_date") or "").strip()
    death_date = (data.get("death_date") or "").strip()

    conn = _connect_tree_db(sdir)
    try:
        cur = conn.execute("SELECT xref FROM persons WHERE xref = ?", (person_xref,)).fetchone()
        if not cur:
            raise FileNotFoundError(person_xref)
        conn.execute(
            """
            UPDATE persons SET
                full_name = ?, given_name = ?, surname = ?, maiden_surname = ?, patronymic = ?, sex = ?,
                birth_date = ?, birth_year = ?, birth_place = ?, residence_place = ?,
                marriage_date = ?, spouse_name = ?, death_date = ?, death_year = ?, death_place = ?,
                religion_ethnicity = ?, notes = ?
            WHERE xref = ?
            """,
            (
                full_name,
                given_combined,
                surname,
                maiden,
                patronymic,
                (data.get("sex") or "").strip()[:1].upper(),
                birth_date,
                _extract_year_simple(birth_date),
                (data.get("birth_place") or "").strip(),
                (data.get("residence_place") or "").strip(),
                (data.get("marriage_date") or "").strip(),
                (data.get("spouse_name") or "").strip(),
                death_date,
                _extract_year_simple(death_date),
                (data.get("death_place") or "").strip(),
                (data.get("religion_ethnicity") or "").strip(),
                (data.get("notes") or "").strip(),
                person_xref,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_person_detail(STANDALONE_TREE_ID, person_xref)["person"]


def delete_standalone_person(person_xref: str) -> None:
    sdir = ensure_standalone_workspace()
    conn = _connect_tree_db(sdir)
    try:
        conn.execute("DELETE FROM persons WHERE xref = ?", (person_xref,))
        conn.execute("DELETE FROM artifacts WHERE person_xref = ?", (person_xref,))
        conn.execute("DELETE FROM search_log WHERE person_xref = ?", (person_xref,))
        conn.execute("DELETE FROM agent_runs WHERE person_xref = ?", (person_xref,))
        conn.execute("DELETE FROM tree_todos WHERE person_xref = ?", (person_xref,))
        conn.execute("DELETE FROM person_links WHERE person_xref = ? OR related_xref = ?", (person_xref, person_xref))
        conn.execute("UPDATE persons SET father_xref = NULL WHERE father_xref = ?", (person_xref,))
        conn.execute("UPDATE persons SET mother_xref = NULL WHERE mother_xref = ?", (person_xref,))
        conn.commit()
    finally:
        conn.close()
    safe_person = re.sub(r"[^a-zA-Z0-9_-]", "", person_xref)
    cdir = sdir / "cases" / safe_person
    if cdir.exists():
        shutil.rmtree(cdir, ignore_errors=True)




def add_standalone_link(person_xref: str, related_xref: str, relation_type: str) -> Dict[str, Any]:
    """Create a bidirectional kinship link between two standalone person cards."""
    rtype = (relation_type or "").strip().lower()
    if rtype not in ("father", "mother", "spouse", "child", "sibling"):
        raise ValueError(f"Unsupported relation_type: {rtype}")
    if not person_xref or not related_xref or person_xref == related_xref:
        raise ValueError("Cannot link a person to themselves.")

    sdir = ensure_standalone_workspace()
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect_tree_db(sdir)
    try:
        _init_tree_schema(conn)
        p1 = conn.execute("SELECT xref, sex FROM persons WHERE xref = ?", (person_xref,)).fetchone()
        p2 = conn.execute("SELECT xref, sex FROM persons WHERE xref = ?", (related_xref,)).fetchone()
        if not p1 or not p2:
            raise FileNotFoundError("One of the standalone persons was not found.")

        # Determine inverse relation type
        if rtype in ("father", "mother"):
            inv_type = "child"
        elif rtype == "child":
            inv_type = "mother" if (p1["sex"] or "").upper() == "F" else "father"
        elif rtype == "spouse":
            inv_type = "spouse"
        else:
            inv_type = "sibling"

        # Remove any prior link between this exact pair
        conn.execute(
            "DELETE FROM person_links WHERE (person_xref = ? AND related_xref = ?) OR (person_xref = ? AND related_xref = ?)",
            (person_xref, related_xref, related_xref, person_xref),
        )
        # If setting father/mother, replace previous father/mother link for that child
        if rtype == "father":
            conn.execute("DELETE FROM person_links WHERE person_xref = ? AND relation_type = 'father'", (person_xref,))
            conn.execute("UPDATE persons SET father_xref = ? WHERE xref = ?", (related_xref, person_xref))
        elif rtype == "mother":
            conn.execute("DELETE FROM person_links WHERE person_xref = ? AND relation_type = 'mother'", (person_xref,))
            conn.execute("UPDATE persons SET mother_xref = ? WHERE xref = ?", (related_xref, person_xref))
        elif rtype == "child":
            if inv_type == "mother":
                conn.execute("DELETE FROM person_links WHERE person_xref = ? AND relation_type = 'mother'", (related_xref,))
                conn.execute("UPDATE persons SET mother_xref = ? WHERE xref = ?", (person_xref, related_xref))
            else:
                conn.execute("DELETE FROM person_links WHERE person_xref = ? AND relation_type = 'father'", (related_xref,))
                conn.execute("UPDATE persons SET father_xref = ? WHERE xref = ?", (person_xref, related_xref))

        conn.execute(
            "INSERT INTO person_links (id, person_xref, related_xref, relation_type, created_at) VALUES (?, ?, ?, ?, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", person_xref, related_xref, rtype, now),
        )
        conn.execute(
            "INSERT INTO person_links (id, person_xref, related_xref, relation_type, created_at) VALUES (?, ?, ?, ?, ?)",
            (f"lnk_{uuid.uuid4().hex[:10]}", related_xref, person_xref, inv_type, now),
        )
        conn.commit()
    finally:
        conn.close()
    return get_person_detail(STANDALONE_TREE_ID, person_xref)


def remove_standalone_link(person_xref: str, related_xref: str) -> Dict[str, Any]:
    """Remove a bidirectional kinship link between two standalone person cards."""
    sdir = ensure_standalone_workspace()
    conn = _connect_tree_db(sdir)
    try:
        _init_tree_schema(conn)
        conn.execute(
            "DELETE FROM person_links WHERE (person_xref = ? AND related_xref = ?) OR (person_xref = ? AND related_xref = ?)",
            (person_xref, related_xref, related_xref, person_xref),
        )
        conn.execute("UPDATE persons SET father_xref = NULL WHERE xref = ? AND father_xref = ?", (person_xref, related_xref))
        conn.execute("UPDATE persons SET mother_xref = NULL WHERE xref = ? AND mother_xref = ?", (person_xref, related_xref))
        conn.execute("UPDATE persons SET father_xref = NULL WHERE xref = ? AND father_xref = ?", (related_xref, person_xref))
        conn.execute("UPDATE persons SET mother_xref = NULL WHERE xref = ? AND mother_xref = ?", (related_xref, person_xref))
        conn.commit()
    finally:
        conn.close()
    return get_person_detail(STANDALONE_TREE_ID, person_xref)


# ---------------- Main Couple (Husband / Wife) Auto-Detection & Direct Ancestors ----------------

def _collect_ancestors_map(
    parents_by_xref: Dict[str, tuple],
    start_xref: Optional[str],
    max_gen: int = 25,
) -> Dict[str, int]:
    """Return {xref: min_generation} for start_xref (gen 0) and all direct biological ancestors."""
    if not start_xref or start_xref not in parents_by_xref:
        return {}
    dist: Dict[str, int] = {start_xref: 0}
    q = deque([(start_xref, 0)])
    while q:
        cur, gen = q.popleft()
        if gen >= max_gen:
            continue
        father, mother = parents_by_xref.get(cur, (None, None))
        for par in (father, mother):
            if par and par in parents_by_xref and par not in dist:
                dist[par] = gen + 1
                q.append((par, gen + 1))
    return dist


def _load_tree_anchors_file(tdir: Path) -> Dict[str, Any]:
    af = tdir / "anchors.json"
    if af.is_file():
        try:
            return json.loads(af.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_tree_anchors_file(tdir: Path, data: Dict[str, Any]) -> None:
    (tdir / "anchors.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_or_detect_tree_anchors(tree_id: str) -> Dict[str, Any]:
    """Return (or auto-detect and persist) the two main anchor spouses (husband & wife) for a GEDCOM tree."""
    if tree_id == STANDALONE_TREE_ID:
        return {"husband_xref": None, "wife_xref": None, "husband": None, "wife": None, "auto_detected": False}

    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        rows = conn.execute(
            "SELECT xref, full_name, surname, maiden_surname, sex, birth_year, is_living, father_xref, mother_xref FROM persons"
        ).fetchall()
        persons_map = {r["xref"]: dict(r) for r in rows}
        parents_map = {r["xref"]: (r["father_xref"], r["mother_xref"]) for r in rows}

        saved = _load_tree_anchors_file(tdir)
        h_xref = saved.get("husband_xref")
        w_xref = saved.get("wife_xref")
        auto_detected = bool(saved.get("auto_detected", False))

        valid_h = h_xref in persons_map if h_xref else False
        valid_w = w_xref in persons_map if w_xref else False

        if not valid_h and not valid_w and persons_map:
            # Auto-detect the main couple uniting the two largest ancestor trees
            fams = conn.execute("SELECT husb_xref, wife_xref FROM families").fetchall()
            anc_cache: Dict[str, int] = {}

            def anc_count(x: Optional[str]) -> int:
                if not x or x not in parents_map:
                    return 0
                if x not in anc_cache:
                    anc_cache[x] = max(0, len(_collect_ancestors_map(parents_map, x)) - 1)
                return anc_cache[x]

            best_score = -1
            best_pair = (None, None)
            for f in fams:
                hx, wx = f["husb_xref"], f["wife_xref"]
                if not hx or not wx or hx not in persons_map or wx not in persons_map:
                    continue
                ah = anc_count(hx)
                aw = anc_count(wx)
                # Strongly prefer a couple where BOTH spouses have ancestor lines going upward
                score = min(ah, aw) * 5 + (ah + aw)
                if hx == "@I1@" or wx == "@I1@":
                    score += 4
                if persons_map[hx].get("is_living") or persons_map[wx].get("is_living"):
                    score += 2
                if score > best_score:
                    best_score = score
                    best_pair = (hx, wx)

            if best_pair[0] or best_pair[1]:
                h_xref, w_xref = best_pair
            else:
                # Fallback: pick @I1@ or person with deepest ancestor tree
                best_single = "@I1@" if "@I1@" in persons_map else max(persons_map.keys(), key=lambda x: anc_count(x))
                if persons_map[best_single].get("sex") == "F":
                    w_xref = best_single
                else:
                    h_xref = best_single

            auto_detected = True
            _save_tree_anchors_file(
                tdir,
                {"husband_xref": h_xref, "wife_xref": w_xref, "auto_detected": True},
            )

        return {
            "husband_xref": h_xref if h_xref in persons_map else None,
            "wife_xref": w_xref if w_xref in persons_map else None,
            "husband": persons_map.get(h_xref) if h_xref else None,
            "wife": persons_map.get(w_xref) if w_xref else None,
            "auto_detected": auto_detected,
        }
    finally:
        conn.close()


def set_tree_anchors(tree_id: str, husband_xref: Optional[str], wife_xref: Optional[str]) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    _save_tree_anchors_file(
        tdir,
        {
            "husband_xref": (husband_xref or "").strip() or None,
            "wife_xref": (wife_xref or "").strip() or None,
            "auto_detected": False,
        },
    )
    return get_or_detect_tree_anchors(tree_id)


def compute_direct_ancestor_sets(tree_id: str) -> Dict[str, Any]:
    anchors = get_or_detect_tree_anchors(tree_id)
    h_xref = anchors.get("husband_xref")
    w_xref = anchors.get("wife_xref")
    if tree_id == STANDALONE_TREE_ID or (not h_xref and not w_xref):
        return {"anchors": anchors, "husband_anc": {}, "wife_anc": {}}

    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        rows = conn.execute("SELECT xref, father_xref, mother_xref FROM persons").fetchall()
        parents_map = {r["xref"]: (r["father_xref"], r["mother_xref"]) for r in rows}
    finally:
        conn.close()

    return {
        "anchors": anchors,
        "husband_anc": _collect_ancestors_map(parents_map, h_xref) if h_xref else {},
        "wife_anc": _collect_ancestors_map(parents_map, w_xref) if w_xref else {},
    }


# ---------------- v0.8.0: Data Backups ----------------

def create_data_backup(reason: str = "manual", keep_last: int = 5) -> Dict[str, Any]:
    """Create a ZIP snapshot of data/ (excluding data/backups/) and rotate older backups."""
    ensure_dirs()
    safe_reason = re.sub(r"[^a-zA-Z0-9_-]+", "_", reason or "manual").strip("_") or "manual"
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    fname = f"RootTrace_data_{ts}_{safe_reason}.zip"
    target = BACKUPS_DIR / fname

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(DATA_DIR.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(DATA_DIR)
            if rel.parts and rel.parts[0] == "backups":
                continue
            try:
                zf.write(p, arcname=str(rel))
            except Exception:
                pass

    # Keep only the newest keep_last backups
    existing = sorted(BACKUPS_DIR.glob("KinshipDesk_data_*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)
    for old_b in existing[keep_last:]:
        try:
            old_b.unlink()
        except Exception:
            pass

    return {
        "filename": fname,
        "size": target.stat().st_size if target.exists() else 0,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "reason": safe_reason,
    }


def list_data_backups() -> List[Dict[str, Any]]:
    ensure_dirs()
    items: List[Dict[str, Any]] = []
    for f in sorted(BACKUPS_DIR.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        st_info = f.stat()
        items.append({
            "filename": f.name,
            "size": st_info.st_size,
            "created_at": datetime.fromtimestamp(st_info.st_mtime).isoformat(timespec="seconds"),
        })
    return items[:25]


def get_backup_file_path(filename: str) -> Path:
    ensure_dirs()
    safe = Path(filename).name
    if not safe or not safe.lower().endswith(".zip") or "/" in filename or "\\" in filename:
        raise ValueError("Invalid backup filename")
    target = (BACKUPS_DIR / safe).resolve()
    if not str(target).startswith(str(BACKUPS_DIR.resolve())) or not target.is_file():
        raise FileNotFoundError(safe)
    return target


# ---------------- v0.8.0: Place -> Parish / Archive Cache ----------------

def _norm_place_key(s: str) -> str:
    s = _norm_ru(s).strip()
    s = re.sub(r"[\.,;()\[\]]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s


def list_place_cache() -> List[Dict[str, Any]]:
    ensure_dirs()
    try:
        data = json.loads(PLACE_CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            data.sort(key=lambda x: _norm_place_key(x.get("place_label") or ""))
            return data
    except Exception:
        pass
    return []


def _save_place_cache(items: List[Dict[str, Any]]) -> None:
    ensure_dirs()
    PLACE_CACHE_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def upsert_place_cache(entry: Dict[str, Any], entry_id: Optional[str] = None, auto_discovered: bool = False) -> Dict[str, Any]:
    items = list_place_cache()
    label = (entry.get("place_label") or entry.get("place_name") or "").strip()
    if not label:
        raise ValueError("Укажите название населённого пункта.")
    key = _norm_place_key(label)
    now = datetime.now().isoformat(timespec="seconds")

    # Find by explicit id or matching normalized key
    target_idx = None
    for idx, it in enumerate(items):
        if entry_id and it.get("id") == entry_id:
            target_idx = idx
            break
        if not entry_id and it.get("place_key") == key:
            target_idx = idx
            break

    # Do not overwrite a manually curated place record with auto-discovered hint
    if target_idx is not None and auto_discovered and not items[target_idx].get("auto_discovered", False):
        return items[target_idx]

    rec = {
        "id": (items[target_idx]["id"] if target_idx is not None else f"plc_{uuid.uuid4().hex[:8]}"),
        "place_key": key,
        "place_label": label,
        "parish": (entry.get("parish") or "").strip(),
        "uezd_region": (entry.get("uezd_region") or "").strip(),
        "archive_name": (entry.get("archive_name") or "").strip(),
        "fund_hint": (entry.get("fund_hint") or "").strip(),
        "archive_url": (entry.get("archive_url") or "").strip(),
        "archive_email": (entry.get("archive_email") or "").strip(),
        "notes": (entry.get("notes") or "").strip(),
        "auto_discovered": bool(auto_discovered) if target_idx is None else bool(items[target_idx].get("auto_discovered") and auto_discovered),
        "updated_at": now,
    }
    if target_idx is not None:
        items[target_idx] = rec
    else:
        items.append(rec)
    _save_place_cache(items)
    return rec


def delete_place_cache(entry_id: str) -> None:
    items = [it for it in list_place_cache() if it.get("id") != entry_id]
    _save_place_cache(items)


def match_place_cache(places: List[str]) -> List[Dict[str, Any]]:
    """Return cached Place -> Parish/Archive hints matching any of the provided place strings."""
    cleaned = [_norm_place_key(p) for p in places if (p or "").strip()]
    if not cleaned:
        return []
    combined = " | ".join(cleaned)
    matched: List[Dict[str, Any]] = []
    seen = set()
    for it in list_place_cache():
        pk = it.get("place_key") or _norm_place_key(it.get("place_label") or "")
        if len(pk) < 3 or it.get("id") in seen:
            continue
        if pk in combined or any(pk in c or (len(c) >= 4 and c in pk) for c in cleaned):
            seen.add(it.get("id"))
            matched.append(it)
    return matched


# ---------------- v0.8.0: Tree Checklist (What to add to MyHeritage / GEDCOM) ----------------

def add_tree_todo(
    tree_id: str,
    person_xref: str,
    text: str,
    fact_type: str = "fact",
    source_ref: str = "",
    source_url: str = "",
    confidence: str = "single-source",
) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Текст пункта пуст.")
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        existing = conn.execute(
            "SELECT * FROM tree_todos WHERE person_xref = ? AND lower(trim(text)) = lower(trim(?))",
            (person_xref, clean_text),
        ).fetchone()
        if existing:
            return dict(existing)
        item = {
            "id": f"todo_{uuid.uuid4().hex[:10]}",
            "person_xref": person_xref,
            "fact_type": (fact_type or "fact").strip()[:40],
            "text": clean_text,
            "source_ref": (source_ref or "").strip(),
            "source_url": (source_url or "").strip(),
            "confidence": (confidence or "single-source").strip()[:40],
            "is_done": 0,
            "created_at": now,
            "done_at": None,
        }
        conn.execute(
            """
            INSERT INTO tree_todos (id, person_xref, fact_type, text, source_ref, source_url, confidence, is_done, created_at, done_at)
            VALUES (:id, :person_xref, :fact_type, :text, :source_ref, :source_url, :confidence, :is_done, :created_at, :done_at)
            """,
            item,
        )
        conn.commit()
        return item
    finally:
        conn.close()


def toggle_tree_todo(tree_id: str, todo_id: str, is_done: bool) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    now = datetime.now().isoformat(timespec="seconds") if is_done else None
    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        conn.execute(
            "UPDATE tree_todos SET is_done = ?, done_at = ? WHERE id = ?",
            (1 if is_done else 0, now, todo_id),
        )
        conn.commit()
        r = conn.execute("SELECT * FROM tree_todos WHERE id = ?", (todo_id,)).fetchone()
        if not r:
            raise FileNotFoundError(todo_id)
        return dict(r)
    finally:
        conn.close()


def delete_tree_todo(tree_id: str, todo_id: str) -> None:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        conn.execute("DELETE FROM tree_todos WHERE id = ?", (todo_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------- v0.8.0: Auto-Ingest Agent search_summary.json / search-log.csv ----------------

def ingest_case_summary(tree_id: str, person_xref: str, force: bool = False, run_id: str = "") -> Dict[str, int]:
    """Read search_summary.json (and fallback search-log.csv) from a case folder and populate search_log, tree_todos, and place_cache."""
    cdir = get_case_dir(tree_id, person_xref)
    summary_file = cdir / "search_summary.json"
    csv_file = cdir / "search-log.csv"
    marker_file = cdir / ".summary_ingested_mtime"

    mtimes = []
    if summary_file.is_file():
        mtimes.append(f"json:{summary_file.stat().st_mtime_ns}")
    if csv_file.is_file():
        mtimes.append(f"csv:{csv_file.stat().st_mtime_ns}")
    if not mtimes:
        return {"logs": 0, "todos": 0, "places": 0}

    sig = "|".join(mtimes)
    if not force and marker_file.is_file():
        try:
            if marker_file.read_text(encoding="utf-8").strip() == sig:
                return {"logs": 0, "todos": 0, "places": 0}
        except Exception:
            pass

    checked_sources: List[Dict[str, Any]] = []
    tree_todos: List[Dict[str, Any]] = []
    place_hints: List[Dict[str, Any]] = []

    if summary_file.is_file():
        try:
            raw = json.loads(summary_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw, dict):
                checked_sources = [x for x in (raw.get("checked_sources") or []) if isinstance(x, dict)]
                tree_todos = [x for x in (raw.get("tree_todos") or []) if isinstance(x, dict)]
                place_hints = [x for x in (raw.get("place_hints") or []) if isinstance(x, dict)]
        except Exception:
            pass

    if not checked_sources and csv_file.is_file():
        try:
            with csv_file.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    src = (row.get("source") or row.get("source_name") or row.get("database") or row.get("База") or "").strip()
                    if not src:
                        continue
                    checked_sources.append({
                        "source_name": src,
                        "query_text": (row.get("query") or row.get("query_text") or row.get("Запрос") or "").strip(),
                        "outcome": (row.get("outcome") or row.get("result") or row.get("status") or "checked").strip(),
                        "notes": (row.get("notes") or row.get("comment") or row.get("Комментарий") or "").strip(),
                        "url": (row.get("url") or row.get("link") or "").strip(),
                    })
        except Exception:
            pass

    logs_added = 0
    todos_added = 0
    places_added = 0

    tdir = get_tree_dir(tree_id)
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect_tree_db(tdir)
    try:
        _init_tree_schema(conn)
        eff_run_id = (run_id or "").strip()
        if not eff_run_id:
            lr = conn.execute(
                "SELECT id FROM agent_runs WHERE person_xref = ? AND status = 'completed' ORDER BY started_at DESC LIMIT 1",
                (person_xref,),
            ).fetchone()
            if lr:
                eff_run_id = lr["id"]
        for src in checked_sources:
            sname = (src.get("source_name") or src.get("source") or "").strip()
            if not sname:
                continue
            qtxt = (src.get("query_text") or src.get("query") or "").strip()
            raw_out = (src.get("outcome") or "checked").strip().lower()
            if any(k in raw_out for k in ("found", "найд", "match", "hit")):
                outcome = "found"
            elif any(k in raw_out for k in ("partial", "зацеп", "lead", "maybe")):
                outcome = "partial"
            elif any(k in raw_out for k in ("block", "captcha", "login", "недоступ", "error")):
                outcome = "blocked"
            elif any(k in raw_out for k in ("not", "пуст", "none", "0", "empty", "нет")):
                outcome = "not_found"
            else:
                outcome = raw_out[:30] or "checked"
            notes = (src.get("notes") or "").strip()
            surl = (src.get("url") or src.get("source_url") or "").strip()

            ex = conn.execute(
                "SELECT id FROM search_log WHERE person_xref = ? AND lower(trim(source_name)) = lower(trim(?)) AND lower(trim(COALESCE(query_text,''))) = lower(trim(?))",
                (person_xref, sname, qtxt),
            ).fetchone()
            if ex:
                conn.execute(
                    "UPDATE search_log SET outcome = ?, notes = ?, source_url = ?, checked_at = ? WHERE id = ?",
                    (outcome, notes, surl, now, ex["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO search_log (id, person_xref, source_name, query_text, outcome, notes, source_url, checked_at, run_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (f"log_{uuid.uuid4().hex[:10]}", person_xref, sname, qtxt, outcome, notes, surl, now, eff_run_id),
                )
                logs_added += 1

        for td in tree_todos:
            txt = (td.get("text") or td.get("action") or "").strip()
            if not txt:
                continue
            ex = conn.execute(
                "SELECT id FROM tree_todos WHERE person_xref = ? AND lower(trim(text)) = lower(trim(?))",
                (person_xref, txt),
            ).fetchone()
            if not ex:
                conn.execute(
                    """
                    INSERT INTO tree_todos (id, person_xref, fact_type, text, source_ref, source_url, confidence, is_done, created_at, done_at, run_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?)
                    """,
                    (
                        f"todo_{uuid.uuid4().hex[:10]}",
                        person_xref,
                        (td.get("fact_type") or "fact").strip()[:40],
                        txt,
                        (td.get("source_ref") or td.get("source") or "").strip(),
                        (td.get("source_url") or td.get("url") or "").strip(),
                        (td.get("confidence") or "single-source").strip()[:40],
                        now,
                        eff_run_id,
                    ),
                )
                todos_added += 1
        conn.commit()
    finally:
        conn.close()

    for ph in place_hints:
        lbl = (ph.get("place_name") or ph.get("place_label") or "").strip()
        if not lbl:
            continue
        if any((ph.get(k) or "").strip() for k in ("parish", "archive_name", "fund_hint", "uezd_region")):
            try:
                upsert_place_cache(ph, auto_discovered=True)
                places_added += 1
            except Exception:
                pass

    try:
        marker_file.write_text(sig, encoding="utf-8")
    except Exception:
        pass

    sync_artifact_ocr_files(tree_id, person_xref)
    return {"logs": logs_added, "todos": todos_added, "places": places_added}


# ---------------- v0.8.2: GEDCOM Media Import & Document OCR Storage ----------------

def import_gedcom_media_item(
    tree_id: str,
    person_xref: str,
    media_source: str,
    title: str = "",
    artifact_type: str = "document",
) -> Dict[str, Any]:
    """Download an HTTP/HTTPS GEDCOM OBJE URL or copy a local image/PDF into uploads/ and register as an artifact."""
    src = (media_source or "").strip()
    if not src:
        raise ValueError("Пустой путь или ссылка медиафайла.")

    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        ex = conn.execute(
            "SELECT * FROM artifacts WHERE person_xref = ? AND source_url = ?",
            (person_xref, src),
        ).fetchone()
        if ex:
            return dict(ex)
    finally:
        conn.close()

    cdir = get_case_dir(tree_id, person_xref)
    uploads_dir = cdir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    is_url = bool(re.match(r"^https?://", src, re.IGNORECASE))
    if is_url:
        parsed = urllib.parse.urlparse(src)
        raw_name = Path(urllib.parse.unquote(parsed.path)).name or "gedcom_media.jpg"
        if "." not in raw_name:
            raw_name += ".jpg"
        safe_name = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ._-]+", "_", raw_name)[:90]
        dest = uploads_dir / safe_name
        if dest.exists():
            dest = uploads_dir / f"{dest.stem}_{uuid.uuid4().hex[:5]}{dest.suffix}"
        host_low = (parsed.netloc or "").lower()
        hdrs = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if "myheritage" in host_low or "mhcache" in host_low:
            hdrs["Referer"] = "https://www.myheritage.com/"
        req = urllib.request.Request(src, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = resp.read()
                if not data:
                    _lg = load_config().get("language", "uk")
                    raise ValueError("Remote file is empty." if _lg == "en" else ("Plik zdalny jest pusty." if _lg == "pl" else "Віддалений файл порожній."))
                dest.write_bytes(data)
        except urllib.error.HTTPError as http_err:
            _lg = load_config().get("language", "uk")
            if http_err.code in (401, 403, 410):
                if _lg == "en":
                    raise RuntimeError(
                        f"Remote GEDCOM link expired or requires login (HTTP {http_err.code}). "
                        "MyHeritage/CDN links in GEDCOM files are temporary. Export a fresh GEDCOM and click 'Update GED', "
                        "or upload the image directly in the Artifacts tab."
                    ) from http_err
                if _lg == "pl":
                    raise RuntimeError(
                        f"Link do pliku z GEDCOM wygasł lub wymaga logowania (HTTP {http_err.code}). "
                        "Linki MyHeritage/CDN w pliku GEDCOM są tymczasowe. Wyeksportuj świeży GEDCOM i kliknij «Aktual. GED» "
                        "lub dodaj plik ręcznie w zakładce «Artefakty»."
                    ) from http_err
                raise RuntimeError(
                    f"Посилання на файл із GEDCOM застаріло або вимагає входу (HTTP {http_err.code}). "
                    "Посилання MyHeritage/CDN у файлі GEDCOM мають обмежений строк дії. "
                    "Щоб зберегти фото локально: експортуйте свіжий GEDCOM і натисніть «Онов. GED», або завантажте файл вручну через форму «Артефакти»."
                ) from http_err
            raise
    else:
        local_p = Path(src)
        if not local_p.is_file():
            raise FileNotFoundError(f"Локальный файл не найден: {src}")
        safe_name = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ._-]+", "_", local_p.name)[:90]
        dest = uploads_dir / safe_name
        if dest.exists():
            dest = uploads_dir / f"{dest.stem}_{uuid.uuid4().hex[:5]}{dest.suffix}"
        shutil.copy2(local_p, dest)

    clean_title = (title or dest.stem).strip()[:140]
    return add_artifact(
        tree_id=tree_id,
        person_xref=person_xref,
        title=clean_title,
        artifact_type=artifact_type or "document",
        source_url=src if is_url else "",
        status="single-source",
        notes=("Imported from GEDCOM media" if load_config().get("language", "uk") == "en" else ("Zaimportowano z mediów GEDCOM" if load_config().get("language", "uk") == "pl" else "Імпортовано з медіафайлів GEDCOM")),
        file_rel_path=f"uploads/{dest.name}",
    )


def get_artifact_by_id(tree_id: str, artifact_id: str) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        r = conn.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if not r:
            raise FileNotFoundError(artifact_id)
        return dict(r)
    finally:
        conn.close()


def save_artifact_ocr(tree_id: str, artifact_id: str, ocr_text: str) -> Dict[str, Any]:
    tdir = get_tree_dir(tree_id)
    conn = _connect_tree_db(tdir)
    try:
        clean = ocr_text.strip()
        conn.execute("UPDATE artifacts SET ocr_text = ? WHERE id = ?", (clean, artifact_id))
        conn.commit()
        r = conn.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if not r:
            raise FileNotFoundError(artifact_id)
        art = dict(r)
        # Keep uploads/<stem>.ocr.txt in sync so manual edits aren't overwritten by stale files
        rel = (art.get("file_rel_path") or "").strip()
        if rel and art.get("person_xref"):
            try:
                cdir = get_case_dir(tree_id, art["person_xref"])
                p = cdir / rel
                p.with_name(p.stem + ".ocr.txt").write_text(clean, encoding="utf-8")
            except Exception:
                pass
        return art
    finally:
        conn.close()


def sync_artifact_ocr_files(tree_id: str, person_xref: str) -> int:
    """Sync uploads/<stem>.ocr.txt (and common agent filename variants) into artifacts.ocr_text."""
    tdir = get_tree_dir(tree_id)
    cdir = get_case_dir(tree_id, person_xref)
    updated = 0
    conn = _connect_tree_db(tdir)
    try:
        rows = conn.execute(
            "SELECT id, file_rel_path, ocr_text FROM artifacts WHERE person_xref = ? AND COALESCE(file_rel_path,'') != ''",
            (person_xref,),
        ).fetchall()
        for r in rows:
            rel = r["file_rel_path"]
            p = cdir / rel
            candidates = [
                p.with_name(p.stem + ".ocr.txt"),
                p.with_name(p.name + ".ocr.txt"),
                p.with_name(p.stem + "_ocr.txt"),
                p.with_name(p.stem + ".ocr.md"),
                p.with_name(p.stem + ".txt"),
            ]
            ocr_file = next((c for c in candidates if c.is_file()), None)
            if ocr_file is not None:
                txt = ocr_file.read_text(encoding="utf-8", errors="replace").strip()
                if txt and txt != (r["ocr_text"] or "").strip():
                    conn.execute("UPDATE artifacts SET ocr_text = ? WHERE id = ?", (txt, r["id"]))
                    updated += 1
        if updated:
            conn.commit()
    finally:
        conn.close()
    return updated


def cleanup_stale_running_runs() -> int:
    """On app startup, mark any leftover 'running' agent runs from previous sessions as 'stopped'."""
    ensure_dirs()
    now = datetime.now().isoformat(timespec="seconds")
    total = 0
    if not TREES_DIR.is_dir():
        return 0
    for tdir in TREES_DIR.iterdir():
        if not tdir.is_dir() or not (tdir / "tree.db").is_file():
            continue
        try:
            conn = _connect_tree_db(tdir)
            try:
                cur = conn.execute(
                    "UPDATE agent_runs SET status = 'stopped', finished_at = ?, exit_code = -1 WHERE status = 'running'",
                    (now,),
                )
                total += cur.rowcount or 0
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
    return total
