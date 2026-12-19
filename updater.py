"""Two-channel update checker for RootTrace and the ex-ussr-kinship-research skill."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple

APP_VERSION = "1.0.2"
APP_REPO = "ShchypanovK/RootTrace"
SKILL_REPO = "DenisSergeevitch/ex-ussr-kinship-research"

_UA = "RootTrace/1.0.2 (+https://github.com/ShchypanovK/RootTrace)"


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
