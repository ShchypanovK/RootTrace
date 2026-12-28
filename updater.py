"""Two-channel update checker and silent in-app updater for RootTrace."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Tuple

APP_VERSION = "1.1.4"
APP_REPO = "ShchypanovK/RootTrace"
SKILL_REPO = "DenisSergeevitch/ex-ussr-kinship-research"

RELEASE_NOTES: Dict[str, Dict[str, Any]] = {
    "1.1.4": {
        "date": "2026-12-28",
        "uk": [
            "🛠️ Виправлено передачу повного тексту звіту в веб-чати Gemini, ChatGPT та Claude: тепер у буфер обміну копіюється увесь звіт дослідження разом із контекстом персони, а не лише заголовок."
        ],
        "en": [
            "🛠️ Fixed sending full report text to Gemini, ChatGPT, and Claude web chats: the entire research report is now copied to the clipboard along with person context, not just the header."
        ],
        "pl": [
            "🛠️ Naprawiono przekazywanie pełnej treści raportu do czatów Gemini, ChatGPT i Claude: do schowka kopiowany jest teraz cały raport z kontekstem osoby, a nie tylko nagłówek."
        ],
    },
    "1.1.3": {
        "date": "2026-12-27",
        "uk": [
            "🤖 Меню «Передати в ШІ ▾» у переглядачі звітів: передавайте готовий звіт у CLI-агент для поглибленого пошуку або копіюйте контекст у веб-чати Gemini, ChatGPT чи Claude в один клік.",
            "✨ Спливаюча панель при виділенні тексту у звіті: виділіть будь-який рядок, архівний шифр чи посилання — з'являться кнопки «Запитати Gemini / Codex / Claude» (під ваш пресет), «У веб-чат» і «Копіювати».",
            "🇵🇱 Повна підтримка польської мови інтерфейсу (перемикач UA / EN / PL у верхній панелі).",
            "🔔 Вікно «Що нового» після автоматичного оновлення програми (також доступне за кліком на версію або в Налаштуваннях).",
            "📖 Оновлені PDF-гайди користувача українською, англійською та польською мовами."
        ],
        "en": [
            "🤖 'Send to AI ▾' menu in the report viewer: continue researching directly in your CLI agent or copy report context to Gemini, ChatGPT, or Claude web chat in one click.",
            "✨ Floating text-selection toolbar inside reports: highlight any line, archival call number, or link to get instant 'Ask Gemini / Codex / Claude' (matching your preset), 'Web chat', and 'Copy' actions.",
            "🇵🇱 Full Polish UI localization (UA / EN / PL switcher in the top bar).",
            "🔔 Automatic 'What's New' changelog popup after app updates (also accessible anytime by clicking the version badge or in Settings).",
            "📖 Updated PDF User Guides in Ukrainian, English, and Polish."
        ],
        "pl": [
            "🤖 Menu «Przekaż do AI ▾» w podglądzie raportu: kontynuuj badania w agencie CLI lub kopiuj kontekst do czatu Gemini, ChatGPT albo Claude jednym kliknięciem.",
            "✨ Pływający pasek zaznaczania tekstu w raporcie: zaznacz dowolną linię, sygnaturę archiwalną lub link, aby użyć «Zapytaj Gemini / Codex / Claude» (zgodnie z presetem), «Do czatu web» lub «Kopiuj».",
            "🇵🇱 Pełna polska wersja językowa interfejsu (przełącznik UA / EN / PL w górnym panelu).",
            "🔔 Okno «Co nowego» otwierane automatycznie po aktualizacji programu (dostępne także po kliknięciu numeru wersji lub w Ustawieniach).",
            "📖 Zaktualizowane przewodniki PDF w języku ukraińskim, angielskim i polskim."
        ],
    },
    "1.1.2": {
        "date": "2026-12-26",
        "uk": [
            "📄 Пакетне завантаження кількох файлів одразу та об'єднання сторінок в один багатосторінковий документ (наприклад, 7 сканів справи про переселення).",
            "🔒 Покращена обробка медіафайлів із GEDCOM при помилці HTTP 403 (MyHeritage) із підказкою та кнопкою швидкого відкриття посилання."
        ],
        "en": [
            "📄 Multi-file document upload and grouping multiple scans into a single multi-page document card.",
            "🔒 Improved GEDCOM media handling on HTTP 403 (MyHeritage) with clear guidance and a direct 'Open URL' button."
        ],
        "pl": [
            "📄 Wieloplikowe dodawanie dokumentów i łączenie wielu skanów w jeden wielostronicowy dokument.",
            "🔒 Ulepszona obsługa plików z GEDCOM przy błędzie HTTP 403 (MyHeritage) z podpowiedzią i przyciskiem otwierania linku."
        ],
    },
    "1.1.1": {
        "date": "2026-12-25",
        "uk": [
            "🛠️ Виправлено помилку відкриття модального вікна «Пов'язати родича» та додано відсутні ключі локалізації."
        ],
        "en": [
            "🛠️ Fixed the 'Link Relative' modal opening error and added missing localization keys."
        ],
        "pl": [
            "🛠️ Naprawiono błąd otwierania okna «Powiąż krewnego» i uzupełniono brakujące klucze tłumaczeń."
        ],
    },
    "1.1.0": {
        "date": "2026-12-24",
        "uk": [
            "🔗 Об'єднання окремих карток родичів (подружжя, батьки, діти, брати/сестри) з автоматичним урахуванням родинних зв'язків під час ШІ-пошуку."
        ],
        "en": [
            "🔗 Linking standalone person cards (spouses, parents, children, siblings) so AI research automatically accounts for family relationships."
        ],
        "pl": [
            "🔗 Łączenie osobnych kart krewnych (małżonkowie, rodzice, dzieci, rodzeństwo) z automatycznym uwzględnianiem pokrewieństwa w wyszukiwaniu AI."
        ],
    },
}


_UA = f"RootTrace/{APP_VERSION} (+https://github.com/{APP_REPO})"

_UPDATE_LOCK = threading.Lock()
_UPDATE_STATE: Dict[str, Any] = {
    "running": False,
    "status": "idle",  # idle | downloading | launching | error
    "progress": 0,
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "version": "",
    "error": "",
    "file_path": "",
}


def _parse_semver(v: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(v or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _get_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def check_app_update(current_version: str = APP_VERSION) -> Dict[str, Any]:
    url = f"https://api.github.com/repos/{APP_REPO}/releases/latest"
    try:
        data = _get_json(url)
        tag = str(data.get("tag_name") or "").strip()
        latest_clean = tag.lstrip("vV")
        installer_url = ""
        for asset in data.get("assets") or []:
            name = str(asset.get("name") or "")
            if name.lower().endswith(".exe") or name.lower().endswith(".zip"):
                installer_url = str(asset.get("browser_download_url") or "")
                if name.lower().endswith(".exe"):
                    break
        update_available = bool(latest_clean) and _parse_semver(latest_clean) > _parse_semver(current_version)
        return {
            "ok": True,
            "current_version": current_version,
            "latest_version": latest_clean or current_version,
            "update_available": update_available,
            "release_url": str(data.get("html_url") or f"https://github.com/{APP_REPO}/releases"),
            "installer_url": installer_url,
            "published_at": str(data.get("published_at") or "")[:10],
        }
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "current_version": current_version,
                "latest_version": current_version,
                "update_available": False,
                "release_url": f"https://github.com/{APP_REPO}/releases",
                "installer_url": "",
                "published_at": "",
            }
        return {"ok": False, "error": f"HTTP {exc.code}", "current_version": current_version}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "current_version": current_version}


def check_skill_update() -> Dict[str, Any]:
    url = f"https://api.github.com/repos/{SKILL_REPO}/commits/main"
    try:
        data = _get_json(url)
        sha = str(data.get("sha") or "")[:7]
        commit = data.get("commit") or {}
        committer = commit.get("committer") or {}
        date_str = str(committer.get("date") or "")[:10]
        msg = str(commit.get("message") or "").splitlines()[0][:120] if commit.get("message") else ""
        return {
            "ok": True,
            "sha": sha,
            "date": date_str,
            "message": msg,
            "repo_url": f"https://github.com/{SKILL_REPO}",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "repo_url": f"https://github.com/{SKILL_REPO}"}


def check_all_updates(current_version: str = APP_VERSION) -> Dict[str, Any]:
    return {
        "app": check_app_update(current_version),
        "skill": check_skill_update(),
    }


def get_app_update_status() -> Dict[str, Any]:
    with _UPDATE_LOCK:
        return dict(_UPDATE_STATE)


def _is_allowed_release_url(url: str) -> bool:
    u = (url or "").strip()
    return (
        u.startswith(f"https://github.com/{APP_REPO}/releases/")
        or u.startswith("https://objects.githubusercontent.com/")
    )


def _launch_windows_silent_installer(installer_path: Path) -> None:
    """Spawn a detached batch helper that waits for exit, runs Inno Setup silently, and relaunches RootTrace."""
    temp_dir = Path(tempfile.gettempdir())
    helper = temp_dir / "roottrace_apply_update.cmd"
    app_exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "ping 127.0.0.1 -n 3 >nul",
        f'"{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS',
    ]
    if app_exe and app_exe.suffix.lower() == ".exe":
        lines.append(f'if exist "{app_exe}" start "" "{app_exe}"')
    lines.append(f'del /f /q "{installer_path}" >nul 2>&1')
    lines.append('(goto) 2>nul & del "%~f0"')
    helper.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")

    creationflags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    subprocess.Popen(
        ["cmd.exe", "/c", str(helper)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )


def _download_and_install_worker(installer_url: str, version: str) -> None:
    try:
        if not installer_url or not _is_allowed_release_url(installer_url):
            raise ValueError("Invalid or unsupported update download URL.")

        safe_ver = re.sub(r"[^0-9A-Za-z._-]", "", version or "latest") or "latest"
        ext = ".exe" if installer_url.lower().split("?", 1)[0].endswith(".exe") else ".zip"
        dest = Path(tempfile.gettempdir()) / f"RootTrace_Update_{safe_ver}{ext}"

        req = urllib.request.Request(installer_url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=60.0) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with _UPDATE_LOCK:
                _UPDATE_STATE["total_bytes"] = total
            with dest.open("wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    pct = int((downloaded * 100) / total) if total > 0 else 0
                    with _UPDATE_LOCK:
                        _UPDATE_STATE["downloaded_bytes"] = downloaded
                        _UPDATE_STATE["progress"] = min(99, max(0, pct))

        if not dest.exists() or dest.stat().st_size < 100_000:
            raise RuntimeError("Downloaded update file is incomplete or corrupted.")

        with _UPDATE_LOCK:
            _UPDATE_STATE["file_path"] = str(dest)
            _UPDATE_STATE["progress"] = 100
            _UPDATE_STATE["status"] = "launching"
            _UPDATE_STATE["running"] = True

        if platform.system() == "Windows" and dest.suffix.lower() == ".exe":
            _launch_windows_silent_installer(dest)
            def _exit_soon() -> None:
                time.sleep(1.2)
                os._exit(0)
            threading.Thread(target=_exit_soon, daemon=True).start()
        else:
            # Non-Windows or zip fallback: keep file saved and mark complete
            with _UPDATE_LOCK:
                _UPDATE_STATE["running"] = False
                _UPDATE_STATE["status"] = "done"
    except Exception as exc:
        with _UPDATE_LOCK:
            _UPDATE_STATE["running"] = False
            _UPDATE_STATE["status"] = "error"
            _UPDATE_STATE["error"] = str(exc)


def start_app_update_download(installer_url: str = "", version: str = "") -> Dict[str, Any]:
    with _UPDATE_LOCK:
        if _UPDATE_STATE.get("running"):
            return dict(_UPDATE_STATE)

    target_url = (installer_url or "").strip()
    target_ver = (version or "").strip()
    if not target_url:
        info = check_app_update(APP_VERSION)
        if not info.get("ok") or not info.get("installer_url"):
            return {
                "running": False,
                "status": "error",
                "progress": 0,
                "error": info.get("error") or "Installer URL not found in latest GitHub release.",
            }
        target_url = str(info["installer_url"])
        target_ver = str(info.get("latest_version") or target_ver)

    with _UPDATE_LOCK:
        _UPDATE_STATE.update({
            "running": True,
            "status": "downloading",
            "progress": 0,
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "version": target_ver,
            "error": "",
            "file_path": "",
        })

    t = threading.Thread(
        target=_download_and_install_worker,
        args=(target_url, target_ver),
        daemon=True,
    )
    t.start()
    return get_app_update_status()
