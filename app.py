"""KinshipDesk v0.4 — Local Windows desktop/web UI & CLI-agent wrapper for multi-GEDCOM genealogy research."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from updater import RELEASE_NOTES, check_all_updates, check_app_update, get_app_update_status, start_app_update_download
from cli_runner import CLI_PRESETS, build_case_prompt, check_cli_available, get_cli_install_status, start_cli_install, start_cli_run, start_ocr_run, stop_cli_run
from geo_and_translit import build_routed_databases
from report_export import (
    export_tree_gedcom_with_notes,
    generate_archive_letter,
    generate_case_html_report,
    html_to_docx_bytes,
    html_to_pdf_file,
    text_to_docx_bytes,
)
from storage import (
    STANDALONE_TREE_ID,
    add_artifact,
    add_search_log,
    add_tree_todo,
    cleanup_stale_running_runs,
    create_data_backup,
    add_standalone_link,
    create_standalone_person,
    remove_standalone_link,
    create_tree_from_gedcom,
    delete_artifact,
    delete_artifact_group,
    delete_place_cache,
    delete_standalone_person,
    delete_tree,
    delete_tree_todo,
    ensure_dirs,
    ensure_standalone_workspace,
    get_agent_run,
    get_ancestor_lineage,
    get_backup_file_path,
    get_case_dir,
    get_or_detect_tree_anchors,
    get_person_detail,
    import_gedcom_media_item,
    list_case_files,
    list_data_backups,
    list_place_cache,
    list_standalone_persons,
    list_trees,
    load_config,
    match_place_cache,
    rename_tree,
    save_artifact_ocr,
    save_config,
    search_persons,
    set_tree_anchors,
    toggle_tree_todo,
    update_standalone_person,
    update_tree_gedcom,
    upsert_place_cache,
)


import sys as _sys
_BUNDLE_DIR = Path(getattr(_sys, "_MEIPASS", Path(__file__).resolve().parent))
BASE_DIR = Path(_sys.executable).resolve().parent if getattr(_sys, "frozen", False) else Path(__file__).resolve().parent
STATIC_DIR = _BUNDLE_DIR / "static" if (_BUNDLE_DIR / "static").is_dir() else (BASE_DIR / "static")

ensure_dirs()
ensure_standalone_workspace()
cleanup_stale_running_runs()

app = FastAPI(title="RootTrace", version="1.1.3")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class TreeAnchorsBody(BaseModel):
    husband_xref: Optional[str] = None
    wife_xref: Optional[str] = None


class RenameTreeBody(BaseModel):
    name: str


class ConfigBody(BaseModel):
    cli_preset: Optional[str] = None
    cli_command_template: Optional[str] = None
    skill_path: Optional[str] = None
    hide_living_in_agent: Optional[bool] = None
    has_familysearch_account: Optional[bool] = None
    has_jewishgen_account: Optional[bool] = None
    has_myheritage_account: Optional[bool] = None
    language: Optional[str] = None
    last_seen_version: Optional[str] = None


class SearchLogBody(BaseModel):
    source_name: str
    query_text: str = ""
    outcome: str = "checked"
    notes: str = ""


class AgentRunBody(BaseModel):
    research_goal: str = ""
    custom_command: str = ""
    quick_test: bool = False
    scope_mode: str = "single"
    generations: int = 1
    surname_filter: str = ""
    refresh_mode: bool = False


class PrepareShareDocxBody(BaseModel):
    person_name: str = ""
    title: str = ""
    content: str = ""
    html_content: str = ""
    launch_viber: bool = False


class PrepareShareTxtBody(BaseModel):
    person_name: str = ""
    title: str = ""
    content: str = ""


class ExportDocxBody(BaseModel):
    title: str = "Письмо в архив"
    content: str = ""
    filename: str = "letter.docx"


class StandalonePersonBody(BaseModel):
    surname: str = ""
    maiden_surname: str = ""
    given_name: str = ""
    patronymic: str = ""
    sex: str = ""
    birth_date: str = ""
    birth_place: str = ""
    residence_place: str = ""
    marriage_date: str = ""
    spouse_name: str = ""
    death_date: str = ""
    death_place: str = ""
    religion_ethnicity: str = ""
    notes: str = ""


class ArchiveLetterBody(BaseModel):
    archive_name: str = "Государственный архив"


class TreeTodoBody(BaseModel):
    text: str
    fact_type: str = "fact"
    source_ref: str = ""
    source_url: str = ""
    confidence: str = "single-source"


class TreeTodoToggleBody(BaseModel):
    is_done: bool


class ImportGedcomMediaBody(BaseModel):
    media_source: str
    title: str = ""
    artifact_type: str = "document"


class SaveOcrBody(BaseModel):
    ocr_text: str = ""


class PlaceCacheBody(BaseModel):
    place_label: str
    parish: str = ""
    uezd_region: str = ""
    archive_name: str = ""
    fund_hint: str = ""
    archive_url: str = ""
    archive_email: str = ""
    notes: str = ""


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse(
        (STATIC_DIR / "index.html").read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


# ---------------- Config & CLI Presets ----------------

@app.get("/api/config")
def api_get_config():
    return {"config": load_config(), "presets": CLI_PRESETS, "app_version": app.version, "release_notes": RELEASE_NOTES}


@app.post("/api/config")
def api_save_config(body: ConfigBody):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    return {"config": save_config(updates)}


@app.get("/api/cli-check")
def api_cli_check(cmd: str = Query("")):
    return check_cli_available(cmd)


class CliInstallBody(BaseModel):
    target: str


@app.post("/api/cli-install")
def api_cli_install(body: CliInstallBody):
    try:
        return start_cli_install(body.target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@app.get("/api/cli-install/status")
def api_cli_install_status():
    return get_cli_install_status()


# ---------------- Isolated GEDCOM Trees ----------------

@app.get("/api/trees")
def api_list_trees():
    return {"trees": list_trees()}


@app.post("/api/trees")
async def api_create_tree(
    file: UploadFile = File(...),
    name: str = Form(""),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Пустой файл GEDCOM.")
    meta = create_tree_from_gedcom(name, file.filename or "tree.ged", raw)
    return {"tree": meta}


@app.post("/api/trees/{tree_id}/reimport")
async def api_reimport_tree(tree_id: str, file: UploadFile = File(...)):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Пустой файл GEDCOM.")
    try:
        meta = update_tree_gedcom(tree_id, file.filename or "tree.ged", raw)
        return {"tree": meta}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")


@app.patch("/api/trees/{tree_id}")
def api_rename_tree(tree_id: str, body: RenameTreeBody):
    try:
        return {"tree": rename_tree(tree_id, body.name)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")


@app.delete("/api/trees/{tree_id}")
def api_delete_tree(tree_id: str):
    try:
        delete_tree(tree_id)
        return {"ok": True}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")


@app.get("/api/trees/{tree_id}/export-gedcom")
def api_export_gedcom(tree_id: str):
    try:
        content = export_tree_gedcom_with_notes(tree_id)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{tree_id}_kinshipdesk.ged"'},
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")



@app.get("/api/trees/{tree_id}/anchors")
def api_get_tree_anchors(tree_id: str):
    try:
        return {"anchors": get_or_detect_tree_anchors(tree_id)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")


@app.post("/api/trees/{tree_id}/anchors")
def api_set_tree_anchors(tree_id: str, body: TreeAnchorsBody):
    try:
        return {"anchors": set_tree_anchors(tree_id, body.husband_xref, body.wife_xref)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")

# ---------------- Persons & Ancestor Lineage (Strictly Scoped to tree_id) ----------------

@app.get("/api/trees/{tree_id}/persons")
def api_search_persons(
    tree_id: str,
    q: str = Query(""),
    filter: str = Query("all"),
    include_living: bool = Query(False),
    limit: int = Query(120, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    try:
        return search_persons(
            tree_id=tree_id,
            query=q,
            filter_mode=filter,
            include_living=include_living,
            limit=limit,
            offset=offset,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Древо не найдено.")


@app.get("/api/trees/{tree_id}/persons/{person_xref}")
def api_person_detail(tree_id: str, person_xref: str):
    try:
        detail = get_person_detail(tree_id, person_xref)
        p = detail["person"]
        cfg = load_config()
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
        has_myheritage_account=bool(cfg.get("has_myheritage_account", True)),
        )
        detail["quick_links"] = routed["quick_links"]
        detail["geo"] = routed["geo"]
        detail["name_variants"] = routed["variants"]["cyrillic"] or detail.get("name_variants") or []
        detail["latin_variants"] = routed["variants"]["latin_polish"]
        detail["is_standalone"] = tree_id == STANDALONE_TREE_ID
        detail["matched_places"] = match_place_cache(
            [p.get("birth_place") or "", p.get("death_place") or "", p.get("residence_place") or ""] + fam_places
        )
        return detail
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Персона не найдена в этом древе.")


# ---------------- Standalone Persons (Bottom-Left Sidebar) ----------------

@app.get("/api/standalone/persons")
def api_list_standalone(q: str = Query("")):
    return {"items": list_standalone_persons(q), "tree_id": STANDALONE_TREE_ID}


@app.post("/api/standalone/persons")
def api_create_standalone(body: StandalonePersonBody):
    if not (body.surname.strip() or body.given_name.strip() or body.maiden_surname.strip()):
        raise HTTPException(status_code=400, detail="Укажите хотя бы фамилию или имя.")
    person = create_standalone_person(body.model_dump())
    return {"person": person, "tree_id": STANDALONE_TREE_ID}


@app.put("/api/standalone/persons/{person_xref}")
def api_update_standalone(person_xref: str, body: StandalonePersonBody):
    try:
        person = update_standalone_person(person_xref, body.model_dump())
        return {"person": person, "tree_id": STANDALONE_TREE_ID}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Отдельная персона не найдена.")


@app.delete("/api/standalone/persons/{person_xref}")
def api_delete_standalone(person_xref: str):
    delete_standalone_person(person_xref)
    return {"ok": True}

class StandaloneLinkBody(BaseModel):
    related_xref: str
    relation_type: str  # father, mother, spouse, child, sibling


@app.post("/api/standalone/persons/{person_xref}/links")
def api_add_standalone_link(person_xref: str, body: StandaloneLinkBody):
    try:
        add_standalone_link(person_xref, body.related_xref, body.relation_type)
        return api_person_detail(STANDALONE_TREE_ID, person_xref)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/standalone/persons/{person_xref}/links/{related_xref}")
def api_remove_standalone_link(person_xref: str, related_xref: str):
    remove_standalone_link(person_xref, related_xref)
    return api_person_detail(STANDALONE_TREE_ID, person_xref)



@app.get("/api/trees/{tree_id}/persons/{person_xref}/lineage")
def api_person_lineage(
    tree_id: str,
    person_xref: str,
    generations: int = Query(1, ge=0, le=8),
    surname_filter: str = Query(""),
):
    cfg = load_config()
    try:
        items = get_ancestor_lineage(
            tree_id=tree_id,
            person_xref=person_xref,
            generations=generations,
            surname_filter=surname_filter,
            hide_living=bool(cfg.get("hide_living_in_agent", True)),
        )
        return {"count": len(items), "items": items}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Персона не найдена.")


# ---------------- Artifacts & Uploads ----------------

def _natural_sort_key(name: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name or "")]


async def _save_upload_file(uploads_dir: Path, uf: UploadFile) -> str:
    safe_name = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁіїєґІЇЄҐ._-]+", "_", Path(uf.filename or "document").name).strip("_") or "document"
    dest = uploads_dir / safe_name
    if dest.exists():
        stem, suf = Path(safe_name).stem, Path(safe_name).suffix
        idx = 2
        while (uploads_dir / f"{stem}_{idx}{suf}").exists():
            idx += 1
        safe_name = f"{stem}_{idx}{suf}"
        dest = uploads_dir / safe_name
    dest.write_bytes(await uf.read())
    return f"uploads/{safe_name}"


@app.post("/api/trees/{tree_id}/persons/{person_xref}/artifacts")
async def api_add_artifact(
    tree_id: str,
    person_xref: str,
    title: str = Form(""),
    artifact_type: str = Form("document"),
    source_url: str = Form(""),
    status: str = Form("single-source"),
    notes: str = Form(""),
    group_as_single: bool = Form(True),
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
):
    upload_list: List[UploadFile] = []
    if file and file.filename:
        upload_list.append(file)
    if files:
        for f_item in files:
            if f_item and f_item.filename:
                upload_list.append(f_item)

    base_title = (title or "").strip()
    if not upload_list:
        art = add_artifact(
            tree_id=tree_id,
            person_xref=person_xref,
            title=base_title or "Без назви",
            artifact_type=artifact_type,
            source_url=source_url,
            status=status,
            notes=notes,
            file_rel_path="",
        )
        return {"artifact": art, "artifacts": [art], "count": 1, "group_id": ""}

    cdir = get_case_dir(tree_id, person_xref)
    uploads_dir = cdir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    if len(upload_list) == 1:
        uf = upload_list[0]
        file_rel = await _save_upload_file(uploads_dir, uf)
        art = add_artifact(
            tree_id=tree_id,
            person_xref=person_xref,
            title=base_title or Path(uf.filename or "document").stem,
            artifact_type=artifact_type,
            source_url=source_url,
            status=status,
            notes=notes,
            file_rel_path=file_rel,
        )
        return {"artifact": art, "artifacts": [art], "count": 1, "group_id": ""}

    # Multiple files uploaded together
    upload_list.sort(key=lambda u: _natural_sort_key(u.filename or ""))
    _lang = load_config().get("language", "uk")
    page_lbl = "p." if _lang == "en" else ("str." if _lang == "pl" else "стор.")
    total = len(upload_list)
    created: List[Dict[str, Any]] = []
    grp_id = f"grp_{uuid.uuid4().hex[:8]}" if group_as_single else ""
    grp_title = base_title or Path(upload_list[0].filename or "document").stem

    for idx, uf in enumerate(upload_list, start=1):
        file_rel = await _save_upload_file(uploads_dir, uf)
        if group_as_single:
            item_title = f"{grp_title} ({page_lbl} {idx}/{total})"
            art = add_artifact(
                tree_id=tree_id,
                person_xref=person_xref,
                title=item_title,
                artifact_type=artifact_type,
                source_url=source_url,
                status=status,
                notes=notes,
                file_rel_path=file_rel,
                group_id=grp_id,
                group_title=grp_title,
                page_num=idx,
            )
        else:
            stem = Path(uf.filename or f"file_{idx}").stem
            item_title = f"{base_title} — {stem}" if base_title else stem
            art = add_artifact(
                tree_id=tree_id,
                person_xref=person_xref,
                title=item_title,
                artifact_type=artifact_type,
                source_url=source_url,
                status=status,
                notes=notes,
                file_rel_path=file_rel,
            )
        created.append(art)

    return {"artifact": created[0], "artifacts": created, "count": len(created), "group_id": grp_id}


@app.delete("/api/trees/{tree_id}/artifacts/{artifact_id}")
def api_delete_artifact(tree_id: str, artifact_id: str):
    delete_artifact(tree_id, artifact_id)
    return {"ok": True}


@app.delete("/api/trees/{tree_id}/artifact-groups/{group_id}")
def api_delete_artifact_group(tree_id: str, group_id: str):
    deleted = delete_artifact_group(tree_id, group_id)
    return {"ok": True, "deleted": deleted}


@app.get("/api/trees/{tree_id}/persons/{person_xref}/files/{rel_path:path}")
def api_get_case_file(tree_id: str, person_xref: str, rel_path: str):
    cdir = get_case_dir(tree_id, person_xref).resolve()
    target = (cdir / rel_path).resolve()
    if not str(target).startswith(str(cdir)) or not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден.")
    return FileResponse(str(target))


# ---------------- Search Log ----------------

@app.post("/api/trees/{tree_id}/persons/{person_xref}/search-log")
def api_add_search_log(tree_id: str, person_xref: str, body: SearchLogBody):
    entry = add_search_log(
        tree_id=tree_id,
        person_xref=person_xref,
        source_name=body.source_name,
        query_text=body.query_text,
        outcome=body.outcome,
        notes=body.notes,
    )
    return {"entry": entry}


# ---------------- CLI Agent Runner & Live Progress ----------------

@app.post("/api/trees/{tree_id}/persons/{person_xref}/prompt-preview")
def api_prompt_preview(tree_id: str, person_xref: str, body: AgentRunBody):
    cfg = load_config()
    prompt = build_case_prompt(
        tree_id=tree_id,
        person_xref=person_xref,
        research_goal=body.research_goal,
        hide_living=bool(cfg.get("hide_living_in_agent", True)),
        scope_mode=body.scope_mode,
        generations=body.generations,
        surname_filter=body.surname_filter,
        refresh_mode=body.refresh_mode,
    )
    return {"prompt": prompt}


@app.post("/api/trees/{tree_id}/persons/{person_xref}/agent-run")
def api_start_agent_run(tree_id: str, person_xref: str, body: AgentRunBody):
    chk = check_cli_available(body.custom_command)
    if not chk["ok"]:
        raise HTTPException(
            status_code=400,
            detail=f"CLI '{chk['executable']}' not found in PATH.",
        )
    run = start_cli_run(
        tree_id=tree_id,
        person_xref=person_xref,
        research_goal=body.research_goal,
        custom_command=body.custom_command,
        quick_test=body.quick_test,
        scope_mode=body.scope_mode,
        generations=body.generations,
        surname_filter=body.surname_filter,
        refresh_mode=body.refresh_mode,
    )
    return {"run": run}


@app.get("/api/trees/{tree_id}/runs/{run_id}")
def api_get_agent_run(tree_id: str, run_id: str):
    try:
        run = get_agent_run(tree_id, run_id)
        log_path = Path(run["log_file"])
        log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        log_mtime = datetime.fromtimestamp(log_path.stat().st_mtime).isoformat(timespec="seconds") if log_path.exists() else run["started_at"]
        log_bytes = log_path.stat().st_size if log_path.exists() else 0
        cdir = get_case_dir(tree_id, run["person_xref"])
        return {
            "run": run,
            "log": log_text,
            "log_mtime": log_mtime,
            "log_bytes": log_bytes,
            "case_files": list_case_files(cdir),
        }
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Запуск не найден.")


@app.post("/api/trees/{tree_id}/runs/{run_id}/stop")
def api_stop_agent_run(tree_id: str, run_id: str):
    stopped = stop_cli_run(tree_id, run_id)
    return {"stopped": stopped}

# ---------------- v1.1.0: Sequential Batch Search Queue ----------------

import threading as _bq_threading
import time as _bq_time

_BATCH_QUEUE_LOCK = _bq_threading.Lock()
_BATCH_QUEUE_STATE: Dict[str, Any] = {
    "running": False,
    "stop_requested": False,
    "current_index": -1,
    "scope_mode": "person",
    "items": [],
}


class BatchQueueItem(BaseModel):
    tree_id: str
    xref: str
    full_name: str = ""


class BatchQueueStartBody(BaseModel):
    items: List[BatchQueueItem]
    scope_mode: str = "person"
    generations: int = 3
    research_goal: str = ""


def _batch_queue_worker(items: List[Dict[str, Any]], scope_mode: str, generations: int, research_goal: str):
    for idx, item in enumerate(items):
        with _BATCH_QUEUE_LOCK:
            if _BATCH_QUEUE_STATE["stop_requested"]:
                for rem in _BATCH_QUEUE_STATE["items"][idx:]:
                    if rem["status"] == "pending":
                        rem["status"] = "stopped"
                break
            _BATCH_QUEUE_STATE["current_index"] = idx
            _BATCH_QUEUE_STATE["items"][idx]["status"] = "running"

        tid = item["tree_id"]
        xref = item["xref"]
        try:
            run = launch_cli_run(
                tree_id=tid,
                person_xref=xref,
                research_goal=research_goal,
                custom_command="",
                quick_test=False,
                scope_mode=scope_mode,
                generations=generations,
                surname_filter="",
                refresh_mode=False,
            )
            run_id = run["id"]
            with _BATCH_QUEUE_LOCK:
                _BATCH_QUEUE_STATE["items"][idx]["run_id"] = run_id

            while True:
                _bq_time.sleep(1.5)
                with _BATCH_QUEUE_LOCK:
                    stop_req = _BATCH_QUEUE_STATE["stop_requested"]
                if stop_req:
                    try:
                        stop_cli_run(tid, run_id)
                    except Exception:
                        pass
                try:
                    cur = get_agent_run(tid, run_id)
                except Exception:
                    break
                st_val = cur.get("status") or "completed"
                if st_val != "running":
                    with _BATCH_QUEUE_LOCK:
                        _BATCH_QUEUE_STATE["items"][idx]["status"] = st_val
                    break
        except Exception as exc:
            with _BATCH_QUEUE_LOCK:
                _BATCH_QUEUE_STATE["items"][idx]["status"] = "failed"
                _BATCH_QUEUE_STATE["items"][idx]["error"] = str(exc)[:300]

    with _BATCH_QUEUE_LOCK:
        _BATCH_QUEUE_STATE["running"] = False
        _BATCH_QUEUE_STATE["current_index"] = -1


@app.get("/api/batch-queue")
def api_get_batch_queue():
    with _BATCH_QUEUE_LOCK:
        return {
            "running": _BATCH_QUEUE_STATE["running"],
            "stop_requested": _BATCH_QUEUE_STATE["stop_requested"],
            "current_index": _BATCH_QUEUE_STATE["current_index"],
            "scope_mode": _BATCH_QUEUE_STATE["scope_mode"],
            "items": [dict(x) for x in _BATCH_QUEUE_STATE["items"]],
        }


@app.post("/api/batch-queue/start")
def api_start_batch_queue(body: BatchQueueStartBody):
    if not body.items:
        raise HTTPException(status_code=400, detail="Queue is empty.")
    with _BATCH_QUEUE_LOCK:
        if _BATCH_QUEUE_STATE["running"]:
            raise HTTPException(status_code=409, detail="Batch queue is already running.")
        prepared = [
            {
                "tree_id": it.tree_id,
                "xref": it.xref,
                "full_name": it.full_name or it.xref,
                "status": "pending",
                "run_id": "",
                "error": "",
            }
            for it in body.items
        ]
        _BATCH_QUEUE_STATE["running"] = True
        _BATCH_QUEUE_STATE["stop_requested"] = False
        _BATCH_QUEUE_STATE["current_index"] = 0
        _BATCH_QUEUE_STATE["scope_mode"] = body.scope_mode or "person"
        _BATCH_QUEUE_STATE["items"] = prepared

    t = _bq_threading.Thread(
        target=_batch_queue_worker,
        args=(prepared, body.scope_mode or "person", body.generations or 3, body.research_goal or ""),
        daemon=True,
    )
    t.start()
    return api_get_batch_queue()


@app.post("/api/batch-queue/stop")
def api_stop_batch_queue():
    active_tid = ""
    active_rid = ""
    with _BATCH_QUEUE_LOCK:
        _BATCH_QUEUE_STATE["stop_requested"] = True
        idx = _BATCH_QUEUE_STATE["current_index"]
        if 0 <= idx < len(_BATCH_QUEUE_STATE["items"]):
            cur = _BATCH_QUEUE_STATE["items"][idx]
            active_tid = cur.get("tree_id") or ""
            active_rid = cur.get("run_id") or ""
    if active_tid and active_rid:
        try:
            stop_cli_run(active_tid, active_rid)
        except Exception:
            pass
    return api_get_batch_queue()



@app.post("/api/trees/{tree_id}/persons/{person_xref}/prepare-share-docx")
def api_prepare_share_docx(tree_id: str, person_xref: str, body: PrepareShareDocxBody):
    import os
    import platform
    import subprocess
    from urllib.parse import quote

    cdir = get_case_dir(tree_id, person_xref)
    raw_name = (body.person_name or "").strip()
    if not raw_name:
        try:
            raw_name = get_person_detail(tree_id, person_xref)["person"].get("full_name") or person_xref
        except Exception:
            raw_name = person_xref
    safe_base = re.sub(r'[\\/:*?"<>|]+', "", raw_name).strip(" .") or "Otchet"
    filename = f"{safe_base}.docx"
    share_dir = cdir / "uploads"
    share_dir.mkdir(parents=True, exist_ok=True)
    target = share_dir / filename

    html_src = (body.html_content or "").strip()
    if not html_src and not (body.content or "").strip():
        rep_html = cdir / "report.html"
        if rep_html.is_file():
            html_src = rep_html.read_text(encoding="utf-8", errors="replace")

    if html_src:
        docx_bytes = html_to_docx_bytes(body.title or raw_name, html_src)
    else:
        docx_bytes = text_to_docx_bytes(body.title or raw_name, body.content or "")

    target.write_bytes(docx_bytes)

    clipboard_ok = False
    if platform.system() == "Windows":
        try:
            env = dict(os.environ)
            env["KINSHIP_SHARE_FILE"] = str(target.resolve())
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-STA",
                    "-Command",
                    "Set-Clipboard -LiteralPath $env:KINSHIP_SHARE_FILE",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
            )
            clipboard_ok = r.returncode == 0
        except Exception:
            clipboard_ok = False

    viber_launched = False
    if body.launch_viber and platform.system() == "Windows":
        try:
            os.startfile("viber://")
            viber_launched = True
        except Exception:
            viber_launched = False

    rel_url = f"/api/trees/{tree_id}/persons/{quote(person_xref)}/files/uploads/{quote(filename)}"
    return {
        "ok": True,
        "filename": filename,
        "file_path": str(target.resolve()),
        "clipboard_ok": clipboard_ok,
        "viber_launched": viber_launched,
        "download_url": rel_url,
    }


@app.post("/api/trees/{tree_id}/persons/{person_xref}/prepare-share-pdf")
def api_prepare_share_pdf(tree_id: str, person_xref: str, body: PrepareShareDocxBody):
    import os
    import platform
    import subprocess
    from urllib.parse import quote

    cdir = get_case_dir(tree_id, person_xref)
    raw_name = (body.person_name or "").strip()
    if not raw_name:
        try:
            raw_name = get_person_detail(tree_id, person_xref)["person"].get("full_name") or person_xref
        except Exception:
            raw_name = person_xref
    safe_base = re.sub(r'[\\/:*?"<>|]+', "", raw_name).strip(" .") or "Otchet"
    filename = f"{safe_base}.pdf"
    share_dir = cdir / "uploads"
    share_dir.mkdir(parents=True, exist_ok=True)
    target = share_dir / filename

    html_src = (body.html_content or "").strip()
    if not html_src and not (body.content or "").strip():
        rep_html = cdir / "report.html"
        if rep_html.is_file():
            html_src = rep_html.read_text(encoding="utf-8", errors="replace")

    ok = html_to_pdf_file(
        title=body.title or raw_name,
        html_text=html_src,
        out_pdf_path=target,
        fallback_plain=body.content or "",
    )
    if not ok:
        return {
            "ok": False,
            "use_browser_print": True,
            "filename": filename,
        }

    clipboard_ok = False
    if platform.system() == "Windows":
        try:
            env = dict(os.environ)
            env["KINSHIP_SHARE_FILE"] = str(target.resolve())
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-STA",
                    "-Command",
                    "Set-Clipboard -LiteralPath $env:KINSHIP_SHARE_FILE",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
            )
            clipboard_ok = r.returncode == 0
        except Exception:
            clipboard_ok = False

    viber_launched = False
    if body.launch_viber and platform.system() == "Windows":
        try:
            os.startfile("viber://")
            viber_launched = True
        except Exception:
            viber_launched = False

    rel_url = f"/api/trees/{tree_id}/persons/{quote(person_xref)}/files/uploads/{quote(filename)}"
    return {
        "ok": True,
        "use_browser_print": False,
        "filename": filename,
        "file_path": str(target.resolve()),
        "clipboard_ok": clipboard_ok,
        "viber_launched": viber_launched,
        "download_url": rel_url,
    }


@app.post("/api/trees/{tree_id}/persons/{person_xref}/prepare-share-txt")
def api_prepare_share_txt(tree_id: str, person_xref: str, body: PrepareShareTxtBody):
    import platform
    import os
    import subprocess
    from urllib.parse import quote

    cdir = get_case_dir(tree_id, person_xref)
    raw_name = (body.person_name or "").strip()
    if not raw_name:
        try:
            raw_name = get_person_detail(tree_id, person_xref)["person"].get("full_name") or person_xref
        except Exception:
            raw_name = person_xref
    # Keep Cyrillic/Latin letters, spaces, hyphens; strip Windows-forbidden filename chars
    safe_base = re.sub(r'[\\/:*?"<>|]+', "", raw_name).strip(" .") or "Otchet"
    filename = f"{safe_base}.txt"
    share_dir = cdir / "uploads"
    share_dir.mkdir(parents=True, exist_ok=True)
    target = share_dir / filename

    content = (body.content or "").strip()
    if not content:
        md_file = cdir / "final-report.md"
        if md_file.is_file():
            content = md_file.read_text(encoding="utf-8", errors="replace").strip()
    if body.title and body.title.strip() and not content.startswith(body.title.strip()):
        content = f"{body.title.strip()}\n{'=' * min(len(body.title.strip()), 60)}\n\n{content}"
    target.write_text(content, encoding="utf-8")

    clipboard_ok = False
    if platform.system() == "Windows":
        try:
            env = dict(os.environ)
            env["KINSHIP_SHARE_FILE"] = str(target.resolve())
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-STA",
                    "-Command",
                    "Set-Clipboard -LiteralPath $env:KINSHIP_SHARE_FILE",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
            )
            clipboard_ok = r.returncode == 0
        except Exception:
            clipboard_ok = False

    rel_url = f"/api/trees/{tree_id}/persons/{quote(person_xref)}/files/uploads/{quote(filename)}"
    return {
        "ok": True,
        "filename": filename,
        "file_path": str(target.resolve()),
        "clipboard_ok": clipboard_ok,
        "download_url": rel_url,
    }


# ---------------- Word (.docx) Export ----------------

@app.post("/api/export-docx")
def api_export_docx(body: ExportDocxBody):
    from urllib.parse import quote
    docx_bytes = text_to_docx_bytes(body.title, body.content)
    safe_ascii = re.sub(r"[^a-zA-Z0-9._-]+", "_", body.filename or "letter.docx")
    if not safe_ascii.lower().endswith(".docx"):
        safe_ascii += ".docx"
    utf8_name = body.filename if (body.filename or "").lower().endswith(".docx") else f"{body.filename or 'letter'}.docx"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_ascii}"; filename*=UTF-8''{quote(utf8_name)}'
        },
    )


# ---------------- Archive Letter & HTML Report ----------------

@app.post("/api/trees/{tree_id}/persons/{person_xref}/archive-letter")
def api_archive_letter(tree_id: str, person_xref: str, body: ArchiveLetterBody):
    text = generate_archive_letter(tree_id, person_xref, archive_name=body.archive_name)
    return {"letter": text}


@app.get("/api/trees/{tree_id}/persons/{person_xref}/report.html", response_class=HTMLResponse)
def api_case_report(tree_id: str, person_xref: str):
    return HTMLResponse(generate_case_html_report(tree_id, person_xref))




# ---------------- v0.8.0: Data Backups ----------------

@app.get("/api/backups")
def api_list_backups():
    return {"backups": list_data_backups()}


@app.post("/api/backups")
def api_create_backup():
    return {"backup": create_data_backup(reason="manual")}


@app.get("/api/backups/{filename}")
def api_download_backup(filename: str):
    try:
        path = get_backup_file_path(filename)
        return FileResponse(str(path), filename=path.name, media_type="application/zip")
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="Бэкап не найден.")


# ---------------- v0.8.0: Place -> Parish / Archive Cache ----------------

@app.get("/api/place-cache")
def api_list_place_cache():
    return {"items": list_place_cache()}


@app.post("/api/place-cache")
def api_create_place_cache(body: PlaceCacheBody):
    try:
        item = upsert_place_cache(body.model_dump(), auto_discovered=False)
        return {"item": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/place-cache/{entry_id}")
def api_update_place_cache(entry_id: str, body: PlaceCacheBody):
    try:
        item = upsert_place_cache(body.model_dump(), entry_id=entry_id, auto_discovered=False)
        return {"item": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/place-cache/{entry_id}")
def api_delete_place_cache(entry_id: str):
    delete_place_cache(entry_id)
    return {"ok": True}


# ---------------- v0.8.0: Tree Checklist (What to add to MyHeritage / GEDCOM) ----------------

@app.post("/api/trees/{tree_id}/persons/{person_xref}/todos")
def api_add_tree_todo(tree_id: str, person_xref: str, body: TreeTodoBody):
    try:
        item = add_tree_todo(
            tree_id=tree_id,
            person_xref=person_xref,
            text=body.text,
            fact_type=body.fact_type,
            source_ref=body.source_ref,
            source_url=body.source_url,
            confidence=body.confidence,
        )
        return {"todo": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.patch("/api/trees/{tree_id}/todos/{todo_id}")
def api_toggle_tree_todo(tree_id: str, todo_id: str, body: TreeTodoToggleBody):
    try:
        return {"todo": toggle_tree_todo(tree_id, todo_id, body.is_done)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Пункт не найден.")


@app.delete("/api/trees/{tree_id}/todos/{todo_id}")
def api_delete_tree_todo(tree_id: str, todo_id: str):
    delete_tree_todo(tree_id, todo_id)
    return {"ok": True}


# ---------------- v0.8.2: GEDCOM Media Import & Document OCR ----------------

@app.post("/api/trees/{tree_id}/persons/{person_xref}/import-gedcom-media")
def api_import_gedcom_media(tree_id: str, person_xref: str, body: ImportGedcomMediaBody):
    try:
        art = import_gedcom_media_item(
            tree_id=tree_id,
            person_xref=person_xref,
            media_source=body.media_source,
            title=body.title,
            artifact_type=body.artifact_type,
        )
        return {"artifact": art}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/trees/{tree_id}/persons/{person_xref}/artifacts/{artifact_id}/ocr")
def api_start_artifact_ocr(tree_id: str, person_xref: str, artifact_id: str):
    chk = check_cli_available()
    if not chk["ok"]:
        raise HTTPException(
            status_code=400,
            detail=f"CLI '{chk['executable']}' not found in PATH.",
        )
    try:
        run = start_ocr_run(tree_id, person_xref, artifact_id)
        return {"run": run}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.put("/api/trees/{tree_id}/artifacts/{artifact_id}/ocr")
def api_save_artifact_ocr(tree_id: str, artifact_id: str, body: SaveOcrBody):
    try:
        return {"artifact": save_artifact_ocr(tree_id, artifact_id, body.ocr_text)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Артефакт не найден.")

@app.get("/api/updates/check")
def api_check_updates():
    return check_all_updates(app.version)


@app.get("/api/updates/app")
def api_check_app_update():
    return check_app_update(app.version)


class UpdateInstallBody(BaseModel):
    installer_url: str = ""
    version: str = ""


@app.post("/api/updates/install")
def api_install_app_update(body: UpdateInstallBody):
    return start_app_update_download(installer_url=body.installer_url, version=body.version)


@app.get("/api/updates/status")
def api_app_update_status():
    return get_app_update_status()


if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8765, reload=False)
