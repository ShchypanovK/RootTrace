/* RootTrace v0.9.0 frontend — Ukrainian (default) & English UI, side-by-side OCR verification */

const state = {
  lang: "uk",
  trees: [],
  activeTreeId: null,
  activePersonXref: null,
  activePersonName: "",
  activeRunId: null,
  runStartedAtMs: null,
  runPollTimer: null,
  elapsedTimer: null,
  config: null,
  presets: {},
  currentCaseFiles: [],
  currentAgentRuns: [],
  currentCaseSummary: {},
  standalonePersons: [],
  currentPersonDetail: null,
  currentQuickLinks: [],
  showAllDbs: false,
  ocrArtifactId: null,
  batchQueue: [],
  batchQueueRunning: false,
  batchPollTimer: null,
};

function t(key, vars = null) {
  const dict = (window.RT_I18N && window.RT_I18N[state.lang]) || (window.RT_I18N && window.RT_I18N.uk) || {};
  const fallback = (window.RT_I18N && window.RT_I18N.uk) || {};
  let s = dict[key] !== undefined ? dict[key] : (fallback[key] !== undefined ? fallback[key] : key);
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      s = s.replaceAll(`{${k}}`, String(v));
    }
  }
  return s;
}

function applyI18n() {
  document.documentElement.lang = state.lang;
  document.title = t("appTitle");
  const btnUk = document.getElementById("btnLangUk");
  const btnEn = document.getElementById("btnLangEn");
  const btnPl = document.getElementById("btnLangPl");
  if (btnUk) btnUk.classList.toggle("active", state.lang === "uk");
  if (btnEn) btnEn.classList.toggle("active", state.lang === "en");
  if (btnPl) btnPl.classList.toggle("active", state.lang === "pl");

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const k = el.getAttribute("data-i18n");
    if (k) el.textContent = t(k);
  });
  document.querySelectorAll("[data-i18n-html]").forEach((el) => {
    const k = el.getAttribute("data-i18n-html");
    if (k) el.innerHTML = t(k);
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
    const k = el.getAttribute("data-i18n-ph");
    if (k) el.setAttribute("placeholder", t(k));
  });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => {
    const k = el.getAttribute("data-i18n-title");
    if (k) el.setAttribute("title", t(k));
  });
  const archInput = document.getElementById("letterArchiveName");
  if (archInput) {
    const val = (archInput.value || "").trim();
    if (!val || val === "Державний архів" || val === "State Archive" || val === "Archiwum Państwowe" || val === "Государственный архив") {
      archInput.value = t("defaultArchiveName");
    }
  }
}

window.setLanguage = async function (lang) {
  const clean = ["uk", "en", "pl"].includes(lang) ? lang : "uk";
  if (state.lang === clean) return;
  state.lang = clean;
  applyI18n();
  try {
    await api("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: clean }),
    });
  } catch (_) {}
  renderTreeList();
  renderStandaloneList();
  if (state.activeTreeId === "_standalone") {
    $("activeTreeBanner").textContent = t("bannerStandalone");
    if (state.activePersonXref) await selectStandalonePerson(state.activePersonXref);
  } else if (state.activeTreeId) {
    updateTreeBanner();
    await loadPersons();
    if (state.activePersonXref) await selectPerson(state.activePersonXref);
  } else {
    $("activeTreeBanner").textContent = state.trees.length ? t("bannerEmpty") : t("bannerNoTrees");
  }
};

const $ = (id) => document.getElementById(id);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtDuration(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}


const GED_MONTHS = {
  JAN: "01", FEB: "02", MAR: "03", APR: "04", MAY: "05", JUN: "06",
  JUL: "07", AUG: "08", SEP: "09", OCT: "10", NOV: "11", DEC: "12",
  "ЯНВ": "01", "ФЕВ": "02", "МАР": "03", "АПР": "04", "МАЙ": "05", "МАЯ": "05", "ИЮН": "06",
  "ИЮЛ": "07", "АВГ": "08", "СЕН": "09", "ОКТ": "10", "НОЯ": "11", "ДЕК": "12",
};

function fmtGedcomDate(raw) {
  const s = String(raw || "").trim();
  if (!s) return "?";
  // BET d1 AND d2
  const bet = s.match(/^BET\s+(.+?)\s+AND\s+(.+)$/i);
  if (bet) return `${fmtGedcomDate(bet[1])}–${fmtGedcomDate(bet[2])}`;

  let prefix = "";
  let rest = s;
  const prefM = rest.match(/^(ABT|ABOUT|CAL|EST|CIR|CA\.?|BEF|BEFORE|AFT|AFTER)\s+(.+)$/i);
  if (prefM) {
    const tag = prefM[1].toUpperCase();
    prefix = tag.startsWith("BEF") ? t("dateBef") : tag.startsWith("AFT") ? t("dateAft") : t("dateAbt");
    rest = prefM[2].trim();
  }
  // ISO yyyy-mm-dd
  const iso = rest.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (iso) return `${prefix}${iso[3].padStart(2, "0")}.${iso[2].padStart(2, "0")}.${iso[1]}`;

  // dd MON yyyy (e.g. 12 APR 1832)
  const full = rest.match(/^(\d{1,2})\s+([A-Za-zА-Яа-яЁё]{3,})\.?\s+(\d{4})$/);
  if (full) {
    const mon = GED_MONTHS[full[2].slice(0, 3).toUpperCase()];
    if (mon) return `${prefix}${full[1].padStart(2, "0")}.${mon}.${full[3]}`;
  }
  // MON yyyy (e.g. APR 1832)
  const monY = rest.match(/^([A-Za-zА-Яа-яЁё]{3,})\.?\s+(\d{4})$/);
  if (monY) {
    const mon = GED_MONTHS[monY[1].slice(0, 3).toUpperCase()];
    if (mon) return `${prefix}${mon}.${monY[2]}`;
  }
  // d.m.yyyy or d/m/yyyy
  const dmy = rest.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/);
  if (dmy) return `${prefix}${dmy[1].padStart(2, "0")}.${dmy[2].padStart(2, "0")}.${dmy[3]}`;

  return `${prefix}${rest}`;
}

function fmtNiceDate(isoStr) {
  if (!isoStr) return "";
  const clean = String(isoStr).replace("T", " ").slice(0, 16);
  const m = clean.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2})$/);
  return m ? `${m[3]}.${m[2]}.${m[1]} ${m[4]}` : clean;
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data.detail) msg = data.detail;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

/* ---------------- In-Window Report Viewer ---------------- */

function hasDesktopSaveApi() {
  return Boolean(window.pywebview && window.pywebview.api && typeof window.pywebview.api.save_file_from_url === "function");
}

async function saveFromLocalUrl(downloadUrl, filename, fileType) {
  if (hasDesktopSaveApi()) {
    const saved = await window.pywebview.api.save_file_from_url(downloadUrl, filename, fileType);
    if (saved && saved.ok) return { ok: true, label: saved.path || saved.filename || filename };
    if (saved && saved.cancelled) return { ok: false, cancelled: true };
    throw new Error((saved && saved.error) || "Save failed");
  }
  const resp = await fetch(downloadUrl);
  const blob = await resp.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 500);
  return { ok: true, label: filename };
}

async function downloadAsWord(title, content, filenameBase) {
  const fname = `${filenameBase || "letter"}.docx`;
  if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.save_docx === "function") {
    const saved = await window.pywebview.api.save_docx(title || t("tabLetter"), content || "", fname);
    if (saved && saved.ok) return { ok: true, label: saved.path || fname };
    if (saved && saved.cancelled) return { ok: false, cancelled: true };
    throw new Error((saved && saved.error) || t("wordExportErr"));
  }
  const res = await fetch("/api/export-docx", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      title: title || t("tabLetter"),
      content: content || "",
      filename: fname,
    }),
  });
  if (!res.ok) throw new Error(t("wordExportErr"));
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 500);
  return { ok: true, label: fname };
}

function openInAppViewer(url, title, isHtml = true, allowWordExport = false) {
  const viewer = $("reportViewer");
  const frame = $("reportViewerFrame");
  const textEl = $("reportViewerText");

  $("reportViewerTitle").textContent = title || t("reportHeroTitleDefault");
  $("reportViewerExternal").href = url;
  $("btnViewerSaveWord").classList.toggle("hidden", !allowWordExport);
  $("shareToastBar").classList.add("hidden");
  updateAiMenuLabels();
  viewer.classList.remove("hidden");
  viewer.scrollTop = 0;

  if (isHtml) {
    textEl.classList.add("hidden");
    frame.classList.remove("hidden");
    frame.style.height = "75vh";
    frame.onload = () => {
      try {
        const doc = frame.contentDocument || frame.contentWindow.document;
        if (doc && doc.body) {
          doc.querySelectorAll("a[href]").forEach((a) => {
            const href = (a.getAttribute("href") || "").trim();
            if (/^https?:\/\//i.test(href)) {
              a.setAttribute("target", "_blank");
              a.setAttribute("rel", "noopener noreferrer");
            }
          });
          const h = Math.max(doc.body.scrollHeight, doc.documentElement.scrollHeight, 520);
          frame.style.height = `${h + 36}px`;
          attachReportSelectionToolbar(doc, frame);
        }
      } catch (_) {
        frame.style.height = "82vh";
      }
    };
    frame.src = url + (url.includes("?") ? "&" : "?") + "_t=" + Date.now();
  } else {
    frame.classList.add("hidden");
    frame.src = "about:blank";
    textEl.classList.remove("hidden");
    textEl.textContent = t("loadingMaterial");
    fetch(url)
      .then((r) => r.text())
      .then((txt) => {
        // Render clickable Markdown links [label](https://...) and bare URLs safely
        const placeholders = [];
        let safe = esc(txt);
        safe = safe.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, href) => {
          const idx = placeholders.length;
          placeholders.push(`<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`);
          return `@@LINK_${idx}@@`;
        });
        safe = safe.replace(/(https?:\/\/[^\s<>"')\]]+)/g, (href) => {
          const clean = href.replace(/[.,;:!?]+$/, "");
          const tail = href.slice(clean.length);
          return `<a href="${clean}" target="_blank" rel="noopener noreferrer">${clean}</a>${tail}`;
        });
        safe = safe.replace(/@@LINK_(\d+)@@/g, (_, i) => placeholders[Number(i)] || "");
        textEl.innerHTML = safe;
      })
      .catch(() => {
        textEl.textContent = t("failedLoadFile");
      });
  }
}

function getViewerSharePayload(maxChars = 600) {
  const title = $("reportViewerTitle").textContent || t("reportHeroTitleDefault");
  let bodyText = "";
  const frame = $("reportViewerFrame");
  const textEl = $("reportViewerText");
  if (!frame.classList.contains("hidden")) {
    try {
      const doc = frame.contentDocument || frame.contentWindow.document;
      if (doc && doc.body) bodyText = (doc.body.innerText || "").trim();
    } catch (_) {}
  } else if (!textEl.classList.contains("hidden")) {
    bodyText = (textEl.textContent || "").trim();
  }
  const normalized = bodyText.replace(/\n{3,}/g, "\n\n");
  const snippet = normalized.slice(0, maxChars);
  const shortText = snippet
    ? `${title}\n\n${snippet}${normalized.length > maxChars ? "..." : ""}`
    : title;
  const fullCopyText = normalized ? `${title}\n\n${normalized}` : title;
  return { title, bodyText: normalized, shortText, fullCopyText };
}

$("btnViewerSaveWord").addEventListener("click", async () => {
  const { title } = getViewerSharePayload();
  const textEl = $("reportViewerText");
  const frame = $("reportViewerFrame");
  let content = "";
  if (!textEl.classList.contains("hidden")) {
    content = textEl.textContent || "";
  } else {
    try {
      const doc = frame.contentDocument || frame.contentWindow.document;
      if (doc && doc.body) content = doc.body.innerText || "";
    } catch (_) {}
  }
  const safeBase = (title || "pismo_v_arhiv").replace(/[\\/:*?"<>|]+/g, "_").slice(0, 60);
  await downloadAsWord(title, content, safeBase);
});

let shareFormat = localStorage.getItem("roottrace_share_fmt") || "docx";

function setShareFormat(fmt) {
  shareFormat = fmt === "pdf" ? "pdf" : "docx";
  localStorage.setItem("roottrace_share_fmt", shareFormat);
  if ($("btnShareFmtDocx")) $("btnShareFmtDocx").classList.toggle("active", shareFormat === "docx");
  if ($("btnShareFmtPdf")) $("btnShareFmtPdf").classList.toggle("active", shareFormat === "pdf");
}
setShareFormat(shareFormat);
if ($("btnShareFmtDocx")) $("btnShareFmtDocx").addEventListener("click", () => setShareFormat("docx"));
if ($("btnShareFmtPdf")) $("btnShareFmtPdf").addEventListener("click", () => setShareFormat("pdf"));

async function prepareAndShareTxt(target, forceFmt = null) {
  if (!state.activeTreeId || !state.activePersonXref) return;
  const fmt = forceFmt || (target === "download" ? "docx" : shareFormat);
  const toast = $("shareToastBar");
  toast.classList.remove("hidden");
  if (fmt === "pdf") toast.textContent = t("toastPdfPreparing");
  try {
  const { title, fullCopyText } = getViewerSharePayload(500000);
  let htmlContent = "";
  const frame = $("reportViewerFrame");
  if (!frame.classList.contains("hidden")) {
    try {
      const doc = frame.contentDocument || frame.contentWindow.document;
      if (doc && doc.documentElement) htmlContent = doc.documentElement.outerHTML;
    } catch (_) {}
  }
  const endpoint = fmt === "pdf" ? "prepare-share-pdf" : "prepare-share-docx";
  const res = await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/${endpoint}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        person_name: state.activePersonName || state.activePersonXref,
        title,
        content: fullCopyText,
        html_content: htmlContent,
        launch_viber: target === "viber",
      }),
    }
  );

  if (fmt === "pdf" && (res.use_browser_print || !res.ok)) {
    toast.textContent = t("toastPdfFallback");
    if (!frame.classList.contains("hidden") && frame.contentWindow) {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } else {
      window.print();
    }
    return;
  }

  if (target === "download") {
    const saveRes = await saveFromLocalUrl(res.download_url, res.filename, fmt);
    toast.textContent = saveRes.cancelled ? t("toastSaveCancelled") : t("toastSaved", { name: saveRes.label || res.filename });
    return;
  }

  if (!res.clipboard_ok) {
    await saveFromLocalUrl(res.download_url, res.filename, fmt);
  }

  const appLabel = target === "whatsapp" ? "WhatsApp" : target === "viber" ? "Viber" : "Telegram";
  if (res.clipboard_ok) {
    toast.textContent = t("toastCopiedWin", { name: res.filename, app: appLabel });
  } else {
    toast.textContent = t("toastDownloaded", { name: res.filename, app: appLabel });
  }

  if (target === "whatsapp") {
    window.open("https://web.whatsapp.com/", "_blank", "noopener");
  } else if (target === "telegram") {
    window.open("https://web.telegram.org/", "_blank", "noopener");
  } else if (target === "viber" && !res.viber_launched) {
    window.open("viber://forward?text=" + encodeURIComponent(title || "RootTrace"), "_blank");
  }
  } catch (err) {
    toast.textContent = "⚠️ " + (err && err.message ? err.message : String(err));
  }
}

async function downloadReportPdf() {
  if (!state.activeTreeId || !state.activePersonXref) return;
  const btn = $("btnDownloadPdf");
  const toast = $("shareToastBar");
  toast.classList.remove("hidden");
  toast.textContent = t("toastPdfPreparing");
  if (btn) btn.disabled = true;
  try {
    const { title, fullCopyText } = getViewerSharePayload(500000);
    let htmlContent = "";
    const frame = $("reportViewerFrame");
    if (!frame.classList.contains("hidden")) {
      try {
        const doc = frame.contentDocument || frame.contentWindow.document;
        if (doc && doc.documentElement) htmlContent = doc.documentElement.outerHTML;
      } catch (_) {}
    }
    const res = await api(
      `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/prepare-share-pdf`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          person_name: state.activePersonName || state.activePersonXref,
          title,
          content: fullCopyText,
          html_content: htmlContent,
        }),
      }
    );
    if (res.use_browser_print || !res.ok) {
      toast.textContent = t("toastPdfFallback");
      if (!frame.classList.contains("hidden") && frame.contentWindow) {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } else {
        window.print();
      }
      return;
    }
    const saveRes = await saveFromLocalUrl(res.download_url, res.filename || "report.pdf", "pdf");
    toast.textContent = saveRes.cancelled ? t("toastSaveCancelled") : t("toastSaved", { name: saveRes.label || res.filename });
  } catch (err) {
    toast.textContent = err.message || String(err);
  } finally {
    if (btn) btn.disabled = false;
  }
}

$("btnShareWhatsApp").addEventListener("click", () => prepareAndShareTxt("whatsapp"));
$("btnShareTelegram").addEventListener("click", () => prepareAndShareTxt("telegram"));
if ($("btnShareViber")) $("btnShareViber").addEventListener("click", () => prepareAndShareTxt("viber"));
$("btnDownloadTxt").addEventListener("click", () => prepareAndShareTxt("download"));
if ($("btnDownloadPdf")) $("btnDownloadPdf").addEventListener("click", downloadReportPdf);

function closeInAppViewer() {
  $("shareToastBar").classList.add("hidden");
  $("reportViewer").classList.add("hidden");
  $("reportViewerFrame").src = "about:blank";
}

document.querySelectorAll(".btn-back-home").forEach((btn) => {
  btn.addEventListener("click", closeInAppViewer);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (!$("reportViewer").classList.contains("hidden")) closeInAppViewer();
    else closeModals();
  }
});

/* ---------------- Modals & Settings ---------------- */

window.closeModals = function () {
  document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));
};
window.openModal = function (id) {
  const el = $(id);
  if (el) el.classList.remove("hidden");
};
window.closeModal = function (id) {
  const el = $(id);
  if (el) el.classList.add("hidden");
  else closeModals();
};

$("btnOpenUpload").addEventListener("click", () => {
  $("uploadTreeForm").reset();
  $("modalUpload").classList.remove("hidden");
});

$("btnOpenSettings").addEventListener("click", async () => {
  const data = await api("/api/config");
  state.config = data.config;
  state.presets = data.presets;
  const sel = $("cfgPreset");
  sel.innerHTML = Object.entries(state.presets)
    .map(([k, v]) => `<option value="${esc(k)}">${esc(v.label)}</option>`)
    .join("");
  sel.value = state.presets[state.config.cli_preset] ? state.config.cli_preset : "custom";
  $("cfgCommand").value = state.config.cli_command_template || "";
  $("cfgSkillPath").value = state.config.skill_path || "";
  $("cfgHideLiving").checked = Boolean(state.config.hide_living_in_agent);
  $("cfgHasFS").checked = state.config.has_familysearch_account !== false;
  $("cfgHasJG").checked = state.config.has_jewishgen_account !== false;
  if ($("cfgHasMH")) $("cfgHasMH").checked = state.config.has_myheritage_account !== false;
  populateSettingsExportSelect();
  $("modalSettings").classList.remove("hidden");
  loadBackupsList();
});

function populateSettingsExportSelect() {
  const sel = $("cfgExportTreeSelect");
  const btn = $("btnSettingsExportGed");
  if (!sel || !btn) return;
  if (!state.trees || !state.trees.length) {
    sel.innerHTML = `<option value="">${esc(t("noTreesToExport"))}</option>`;
    sel.disabled = true;
    btn.disabled = true;
    return;
  }
  sel.disabled = false;
  btn.disabled = false;
  sel.innerHTML = state.trees
    .map((tr) => `<option value="${esc(tr.id)}">${esc(tr.name)} (${tr.person_count})</option>`)
    .join("");
  if (state.activeTreeId && state.trees.some((tr) => tr.id === state.activeTreeId)) {
    sel.value = state.activeTreeId;
  }
}

if ($("btnSettingsExportGed")) {
  $("btnSettingsExportGed").addEventListener("click", () => {
    const sel = $("cfgExportTreeSelect");
    if (!sel || !sel.value) return;
    const tr = (state.trees || []).find((x) => x.id === sel.value);
    exportTreeGedcom(sel.value, tr ? tr.name : "tree");
  });
}

$("cfgPreset").addEventListener("change", (e) => {
  const preset = state.presets[e.target.value];
  if (preset) $("cfgCommand").value = preset.template;
});

$("settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      cli_preset: $("cfgPreset").value,
      cli_command_template: $("cfgCommand").value,
      skill_path: $("cfgSkillPath").value,
      hide_living_in_agent: $("cfgHideLiving").checked,
      has_familysearch_account: $("cfgHasFS").checked,
      has_jewishgen_account: $("cfgHasJG").checked,
      has_myheritage_account: $("cfgHasMH") ? $("cfgHasMH").checked : true,
    }),
  });
  closeModals();
});

/* ---------------- Trees (Strictly Isolated) ---------------- */

async function loadTrees() {
  const data = await api("/api/trees");
  state.trees = data.trees || [];
  renderTreeList();
  if (state.activeTreeId && !state.trees.some((tr) => tr.id === state.activeTreeId)) {
    state.activeTreeId = null;
    state.activePersonXref = null;
  }
  if (!state.activeTreeId && state.trees.length > 0) {
    selectTree(state.trees[0].id);
  } else if (state.trees.length === 0) {
    $("activeTreeBanner").textContent = t("bannerNoTrees");
    $("personList").innerHTML = "";
    $("personWorkspace").classList.add("hidden");
    $("emptyState").classList.remove("hidden");
  }
}

function renderTreeList() {
  const el = $("treeList");
  if (!state.trees.length) {
    el.innerHTML = `<div class="muted" style="padding:8px;">${esc(t("noTrees"))}</div>`;
    return;
  }
  el.innerHTML = state.trees
    .map((tr) => {
      const active = tr.id === state.activeTreeId ? "active" : "";
      return `
        <div class="tree-item ${active}" data-tree-id="${esc(tr.id)}">
          <div class="tree-item-title">🌳 ${esc(tr.name)}</div>
          <div class="tree-item-meta">
            ${esc(t("treeMetaPersons"))}: ${tr.person_count} · ${esc(t("treeMetaBricks"))}: ${tr.brick_wall_count} · ${esc(t("treeMetaLiving"))}: ${tr.living_count}
          </div>
          <div class="tree-item-actions">
            <button class="btn btn-secondary btn-xs" title="${esc(t("btnReimportTitle"))}" onclick="event.stopPropagation(); openReimportModal('${esc(tr.id)}', '${esc(tr.name)}')">${esc(t("btnReimport"))}</button>
            <button class="btn btn-secondary btn-xs" title="${esc(t("btnRenameTitle"))}" onclick="event.stopPropagation(); renameTreePrompt('${esc(tr.id)}', '${esc(tr.name)}')">${esc(t("btnRename"))}</button>
            <button class="btn btn-danger btn-xs" title="${esc(t("btnDeleteTreeTitle"))}" onclick="event.stopPropagation(); deleteTreeConfirm('${esc(tr.id)}', '${esc(tr.name)}')">✕</button>
          </div>
        </div>
      `;
    })
    .join("");

  el.querySelectorAll(".tree-item").forEach((node) => {
    node.addEventListener("click", () => selectTree(node.dataset.treeId));
  });
}

window.renameTreePrompt = async function (treeId, currentName) {
  const name = prompt(t("promptRenameTree"), currentName);
  if (!name || !name.trim()) return;
  await api(`/api/trees/${treeId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name.trim() }),
  });
  await loadTrees();
  if (state.activeTreeId === treeId) updateTreeBanner();
};

window.deleteTreeConfirm = async function (treeId, name) {
  if (!confirm(`${t("confirmDeleteTree")} («${name}»)`)) return;
  await api(`/api/trees/${treeId}`, { method: "DELETE" });
  await loadTrees();
};

window.exportTreeGedcom = async function (treeId, treeName) {
  try {
    const res = await fetch(`/api/trees/${encodeURIComponent(treeId)}/export-gedcom`);
    if (!res.ok) throw new Error(t("exportGedErr"));
    const blob = await res.blob();
    const safeName = (treeName || "tree").replace(/[\\/:*?"<>|]+/g, "_").trim() || "tree";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${safeName}_RootTrace.ged`;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 600);
  } catch (err) {
    alert(`${t("exportGedErr")}: ${err.message || err}`);
  }
};

$("uploadTreeForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = $("uploadTreeFile").files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("name", $("uploadTreeName").value.trim());
  const data = await api("/api/trees", { method: "POST", body: fd });
  closeModals();
  state.activeTreeId = data.tree.id;
  await loadTrees();
  selectTree(data.tree.id);
});

function updateTreeBanner() {
  const tr = state.trees.find((x) => x.id === state.activeTreeId);
  $("activeTreeBanner").textContent = tr
    ? `${t("bannerTreePrefix")}${tr.name}`
    : t("bannerSelectTree");
}

async function selectTree(treeId) {
  state.activeTreeId = treeId;
  state.activePersonXref = null;
  stopPolling();
  renderTreeList();
  renderStandaloneList();
  updateTreeBanner();
  if ($("btnOpenAnchors")) $("btnOpenAnchors").classList.remove("hidden");
  $("personSearch").disabled = false;
  $("personFilter").disabled = false;
  $("chkIncludeLiving").disabled = false;
  $("personWorkspace").classList.add("hidden");
  $("emptyState").classList.remove("hidden");
  await loadPersons();
}

/* ---------------- Persons List (Scoped to Active Tree) ---------------- */

let searchDebounce = null;
$("personSearch").addEventListener("input", () => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(loadPersons, 220);
});
$("personFilter").addEventListener("change", loadPersons);
$("chkIncludeLiving").addEventListener("change", loadPersons);

function formatPersonNameWithBiggerSurname(p) {
  const full = String(p.full_name || "");
  const surnames = [];
  for (const raw of [p.surname, p.maiden_surname]) {
    const clean = String(raw || "").trim();
    if (clean && !surnames.some((x) => x.toLowerCase() === clean.toLowerCase())) {
      surnames.push(clean);
    }
  }
  if (!surnames.length) return esc(full);
  // Sort longest first so compound surnames match before substrings
  surnames.sort((a, b) => b.length - a.length);
  let html = esc(full);
  for (const s of surnames) {
    const safeS = esc(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp(`(?<![\p{L}\p{N}_])(${safeS})(?![\p{L}\p{N}_])`, "giu");
    html = html.replace(re, '<span class="person-surname">$1</span>');
  }
  return html;
}

function renderStandaloneMiddleColumn() {
  $("personSearch").disabled = true;
  $("personSearch").value = "";
  $("personFilter").disabled = true;
  $("chkIncludeLiving").disabled = true;
  const items = state.standalonePersons || [];
  $("personListStats").textContent = `${t("statsStandalone")}${items.length}`;
  const el = $("personList");
  if (!items.length) {
    el.innerHTML = `<div class="muted" style="padding:10px;">${esc(t("standaloneEmptyHint"))}</div>`;
    return;
  }
  el.innerHTML = items
    .map((p) => {
      const active = p.xref === state.activePersonXref ? "active" : "";
      const years = `${p.birth_year || "?"} – ${p.death_year || "?"}`;
      const plc = p.birth_place || p.residence_place || t("noPlace");
      return `
        <div class="person-row ${active}" data-standalone-xref="${esc(p.xref)}">
          <div class="person-row-top">
            <div class="person-name">${formatPersonNameWithBiggerSurname(p)}</div>
            <span class="badge badge-standalone">${esc(t("tagStandalone"))}</span>
          </div>
          <div class="person-meta">${esc(years)} · ${esc(plc)}</div>
          <div class="person-badges">
            ${p.has_report ? `<span class="badge badge-done">${esc(t("badgeResearched"))}</span>` : ""}
          </div>
        </div>
      `;
    })
    .join("");
  el.querySelectorAll(".person-row[data-standalone-xref]").forEach((node) => {
    node.addEventListener("click", () => selectStandalonePerson(node.dataset.standaloneXref));
  });
}

async function loadPersons() {
  if (!state.activeTreeId) return;
  if (state.activeTreeId === "_standalone") {
    renderStandaloneMiddleColumn();
    return;
  }
  const params = new URLSearchParams({
    q: $("personSearch").value.trim(),
    filter: $("personFilter").value,
    include_living: $("chkIncludeLiving").checked ? "true" : "false",
    limit: "200",
  });
  const data = await api(`/api/trees/${state.activeTreeId}/persons?${params}`);
  $("personListStats").textContent = `${t("statsFound")}${data.total}`;
  const el = $("personList");
  if (!data.items.length) {
    el.innerHTML = `<div class="muted" style="padding:10px;">${esc(t("noPersonsFilter"))}</div>`;
    return;
  }
  el.innerHTML = data.items
    .map((p) => {
      const active = p.xref === state.activePersonXref ? "active" : "";
      const years = `${p.birth_year || "?"} – ${p.death_year || (p.is_living ? t("livingShort") : "?")}`;
      const isBrick = Boolean(p.is_brick_wall);
      const directBadge = p.direct_line
        ? `<span class="direct-badge direct-badge-${esc(p.direct_line)}" title="${esc(p.direct_tooltip || "")}">${esc(p.direct_label || t("lblDirectDefault"))}</span>`
        : "";
      return `
        <div class="person-row ${active}" data-xref="${esc(p.xref)}">
          <div class="person-row-main">
            <div class="person-row-name">${formatPersonNameWithBiggerSurname(p)}</div>
            <div class="person-row-sub">${esc(years)} · ${esc(p.birth_place || t("placeBirthUnknown"))}</div>
            <div>
              ${p.is_researched ? `<span class="pill-mini pill-ok">${esc(t("pillResearched"))}</span>` : ""}
              ${isBrick ? `<span class="pill-mini pill-warn">${esc(t("pillBrick"))}</span>` : ""}
              ${p.artifact_count > 0 ? `<span class="pill-mini pill-ok">${esc(t("pillArtifacts"))}${p.artifact_count}</span>` : ""}
              ${p.search_count > 0 ? `<span class="pill-mini">${esc(t("pillChecks"))}${p.search_count}</span>` : ""}
              ${p.todo_open_count > 0 ? `<span class="pill-mini pill-ok">${esc(t("pillTodoOpen"))}${p.todo_open_count}</span>` : ""}
            </div>
          </div>
          <div class="person-row-right">
            ${directBadge}
            <button type="button" class="bq-row-btn ${isInBatchQueue(state.activeTreeId, p.xref) ? "in-queue" : ""}" title="${esc(isInBatchQueue(state.activeTreeId, p.xref) ? t("bqToggleRem") : t("bqToggleAdd"))}" onclick="event.stopPropagation(); toggleBatchQueueItem('${esc(state.activeTreeId)}', '${esc(p.xref)}', '${esc(p.full_name)}')">${isInBatchQueue(state.activeTreeId, p.xref) ? "✓" : "＋"}</button>
          </div>
        </div>
      `;
    })
    .join("");

  el.querySelectorAll(".person-row").forEach((node) => {
    node.addEventListener("click", () => selectPerson(node.dataset.xref));
  });
}

/* ---------------- Ancestor Lineage Preview ---------------- */

let lineageDebounce = null;

function getScopePayload() {
  const mode = $("agentScopeMode").value;
  return {
    scope_mode: mode,
    generations: mode === "lineage" ? parseInt($("lineageGenerations").value, 10) || 1 : 0,
    surname_filter: mode === "lineage" ? $("lineageSurname").value.trim() : "",
  };
}

async function loadLineagePreview() {
  if (!state.activeTreeId || !state.activePersonXref) return;
  if ($("agentScopeMode").value !== "lineage") return;
  const gen = parseInt($("lineageGenerations").value, 10) || 1;
  const surn = $("lineageSurname").value.trim();
  const params = new URLSearchParams({
    generations: String(gen),
    surname_filter: surn,
  });
  try {
    const data = await api(
      `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/lineage?${params}`
    );
    const items = data.items || [];
    const el = $("lineagePreview");
    if (!items.length) {
      el.innerHTML = `<span class="muted">${esc(t("lineageEmpty"))}</span>`;
      return;
    }
    const header = `<span class="muted">${esc(t("lineageHeader"))} (${items.length}):</span>`;
    const chips = items
      .map((it) => {
        const yrs = `${it.birth_year || "?"}–${it.death_year || "?"}`;
        const genLabel = it.generation === 0 ? "0" : `+${it.generation}`;
        return `<span class="lineage-chip" title="${esc(it.relation_label)} · ${esc(it.birth_place || t("placeUnknown"))}" onclick="selectPerson('${esc(it.xref)}')">
          <span class="lineage-gen-tag">${genLabel}</span>
          <span>${esc(it.full_name)}</span>
          <span class="muted">(${esc(yrs)})</span>
        </span>`;
      })
      .join("");
    el.innerHTML = header + chips;
  } catch (_) {
    $("lineagePreview").innerHTML = `<span class="muted">${esc(t("lineageErr"))}</span>`;
  }
}

$("agentScopeMode").addEventListener("change", () => {
  const isLineage = $("agentScopeMode").value === "lineage";
  $("lineageControls").classList.toggle("hidden", !isLineage);
  if (isLineage) loadLineagePreview();
});
$("lineageGenerations").addEventListener("change", loadLineagePreview);
$("lineageSurname").addEventListener("input", () => {
  clearTimeout(lineageDebounce);
  lineageDebounce = setTimeout(loadLineagePreview, 250);
});

/* ---------------- Saved Report Box (Inside Family Card) & Case Files ---------------- */

function renderFamilyReportBox(files, summary, isRunning = false) {
  const btn = $("btnOpenSavedReport");
  const refreshBtn = $("btnRefreshData");
  const hasHtml = (files || []).some((f) => f.rel_path.toLowerCase() === "report.html");
  const hasMd = (files || []).some((f) => f.rel_path.toLowerCase() === "final-report.md");
  const reqCount = (files || []).filter((f) => f.rel_path.toLowerCase().startsWith("requests/")).length;
  const isResearched = Boolean(hasHtml || hasMd || (summary && summary.is_researched));

  if (isRunning) {
    btn.disabled = true;
    $("reportHeroTitle").textContent = t("reportHeroTitleDefault");
    $("reportHeroMeta").textContent = t("reportHeroMetaRunning");
    refreshBtn.classList.add("hidden");
    btn.onclick = null;
    return;
  }

  if (!isResearched) {
    btn.disabled = true;
    $("reportHeroTitle").textContent = t("reportHeroTitleDefault");
    $("reportHeroMeta").textContent = t("reportHeroMetaWait");
    refreshBtn.classList.add("hidden");
    btn.onclick = null;
    return;
  }

  btn.disabled = false;
  refreshBtn.classList.remove("hidden");
  const primaryRel = hasHtml ? "report.html" : hasMd ? "final-report.md" : "";
  const primaryIsHtml = hasHtml || !hasMd;
  const checkedStr = summary && summary.last_checked_at ? `${t("reportChecked")}${fmtNiceDate(summary.last_checked_at)}` : t("reportHeroMetaSaved");
  const metaParts = [checkedStr];
  if (reqCount > 0) metaParts.push(`${t("reportDrafts")}${reqCount}`);
  const newTodos = (summary && summary.new_todos_count) || 0;
  const newLogs = (summary && summary.new_logs_count) || 0;
  if (newTodos > 0 || newLogs > 0) {
    const bits = [];
    if (newTodos > 0) bits.push(`+${newTodos} ${t("reportNewFacts")}`);
    if (newLogs > 0) bits.push(`+${newLogs} ${t("reportNewLogs")}`);
    metaParts.push(`${t("reportNewDiff")}${bits.join(" · ")}`);
  }

  $("reportHeroTitle").textContent = hasHtml || hasMd ? t("reportHeroTitleOpen") : t("reportHeroTitleSummary");
  $("reportHeroMeta").textContent = metaParts.join(" · ");

  btn.onclick = () => {
    const base = `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}`;
    const targetUrl = primaryRel ? `${base}/files/${primaryRel}` : `${base}/report.html`;
    openInAppViewer(targetUrl, `${t("reportTitlePrefix")}${state.activePersonName}`, primaryIsHtml);
  };
}

function prettyFileLabel(relPath) {
  const low = relPath.toLowerCase();
  if (low === "final-report.md") return t("textReport");
  if (low.startsWith("requests/")) {
    const clean = relPath.replace(/^requests\//i, "").replace(/\.(md|txt|html)$/i, "").replace(/[_-]+/g, " ");
    return `${t("letterPrefix")}${clean}`;
  }
  return relPath.replace(/\.(md|txt|html)$/i, "");
}

function fileIcon(relPath) {
  const low = relPath.toLowerCase();
  if (low === "report.html" || low === "final-report.md") return "📄";
  if (low.startsWith("requests/")) return "✉️";
  if (low.startsWith("uploads/")) return "📎";
  if (low.startsWith("sources/")) return "🔎";
  return "📁";
}

function renderCaseFiles(files) {
  state.currentCaseFiles = files || [];
  const pXref = state.activePersonXref;
  const showService = $("chkShowServiceFiles").checked;
  const serviceCount = state.currentCaseFiles.filter((f) => f.is_service).length;
  $("serviceFilesLabel").textContent = `${t("chkServiceFiles")} (${serviceCount})`;

  // 1. Dedicated section: Archive letter drafts (requests/*) styled like Quick Search buttons
  const letterFiles = state.currentCaseFiles.filter(
    (f) => !f.is_service && f.rel_path.toLowerCase().startsWith("requests/")
  );
  const lettersBox = $("lettersSectionBox");
  const lettersEl = $("caseLettersList");
  if (letterFiles.length) {
    lettersBox.classList.remove("hidden");
    lettersEl.innerHTML = letterFiles
      .map((f) => {
        const title = f.display_title || prettyFileLabel(f.rel_path).replace(/^(Письмо|Лист|Letter):\s*/i, "");
        return `<button type="button" class="letter-link-btn" data-rel="${esc(f.rel_path)}" data-title="${esc(title)}">✉️ ${esc(title)}</button>`;
      })
      .join("");
    lettersEl.querySelectorAll(".letter-link-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rel = btn.dataset.rel;
        const title = btn.dataset.title || prettyFileLabel(rel);
        const url = `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(pXref)}/files/${rel}`;
        const isHtml = /\.html?$/i.test(rel);
        openInAppViewer(url, title, isHtml, true);
      });
    });
  } else {
    lettersBox.classList.add("hidden");
    lettersEl.innerHTML = "";
  }

  // 2. Remaining materials (excluding report.html and requests/ unless service files are shown)
  const visible = state.currentCaseFiles.filter((f) => {
    if (!showService && f.is_service) return false;
    if (!showService && f.rel_path.toLowerCase() === "report.html") return false;
    if (!showService && f.rel_path.toLowerCase().startsWith("requests/")) return false;
    return true;
  });

  const el = $("caseFilesList");
  if (!visible.length) {
    el.innerHTML = `<span class="muted">${esc(t("noCaseFiles"))}${serviceCount ? esc(t("serviceHiddenNote")) : ""}.</span>`;
    return;
  }

  el.innerHTML = visible
    .map((f) => {
      const cls = f.is_service ? "case-file-link service-file" : "case-file-link";
      const label = f.is_service ? f.rel_path : (f.display_title || prettyFileLabel(f.rel_path));
      return `<button type="button" class="${cls}" data-rel="${esc(f.rel_path)}" data-title="${esc(label)}">${fileIcon(f.rel_path)} ${esc(label)}</button>`;
    })
    .join("");

  el.querySelectorAll(".case-file-link").forEach((btn) => {
    btn.addEventListener("click", () => {
      const rel = btn.dataset.rel;
      const title = btn.dataset.title || prettyFileLabel(rel);
      const url = `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(pXref)}/files/${rel}`;
      const isHtml = /\.html?$/i.test(rel);
      const isImgOrPdf = /\.(png|jpe?g|webp|gif|pdf)$/i.test(rel);
      const isLetter = rel.toLowerCase().startsWith("requests/");
      if (isImgOrPdf) {
        window.open(url, "_blank");
      } else {
        openInAppViewer(url, `${title} — ${state.activePersonName}`, isHtml, isLetter);
      }
    });
  });
}

$("chkShowServiceFiles").addEventListener("change", () => {
  renderCaseFiles(state.currentCaseFiles);
});

/* ---------------- Person Detail Workspace ---------------- */

function resetTerminalView() {
  stopPolling();
  state.activeRunId = null;
  $("liveProgressBar").classList.add("hidden");
  $("agentTerminal").textContent = t("termReady");
  $("agentRunIdLabel").textContent = "";
  $("btnStopAgent").classList.add("hidden");
  $("btnRunAgent").disabled = false;
  $("btnQuickTest").disabled = false;
  if ($("btnRefreshData")) $("btnRefreshData").disabled = false;
  if ($("runHistorySelect")) $("runHistorySelect").value = "";
}

function populateRunHistory(runs) {
  state.currentAgentRuns = runs || [];
  const sel = $("runHistorySelect");
  if (!state.currentAgentRuns.length) {
    sel.classList.add("hidden");
    sel.innerHTML = "";
    return;
  }
  const statusShort = {
    running: t("runShortRunning"),
    completed: t("runShortCompleted"),
    failed: t("runShortFailed"),
    stopped: t("runShortStopped"),
  };
  sel.classList.remove("hidden");
  sel.innerHTML =
    `<option value="">${esc(t("cleanLogOpt"))} (${state.currentAgentRuns.length} ${esc(t("pastRuns"))}) —</option>` +
    state.currentAgentRuns
      .map((r) => {
        const ts = (r.started_at || "").replace("T", " ").slice(0, 16);
        const st = statusShort[r.status] || r.status;
        return `<option value="${esc(r.id)}">${esc(ts)} · ${esc(st)}</option>`;
      })
      .join("");
}

$("runHistorySelect").addEventListener("change", (e) => {
  const runId = e.target.value;
  if (!runId) {
    resetTerminalView();
  } else {
    pollRunOnce(runId);
  }
});

async function copyTextWithFeedback(text, btn) {
  const payload = String(text || "");
  if (!payload) return;
  let ok = false;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(payload);
      ok = true;
    } catch (_) {
      ok = false;
    }
  }
  if (!ok) {
    try {
      const ta = document.createElement("textarea");
      ta.value = payload;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ok = document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (_) {
      ok = false;
    }
  }
  if (ok && btn) {
    const prev = btn.dataset.origLabel || btn.textContent;
    btn.dataset.origLabel = prev;
    btn.textContent = t("btnCopied");
    btn.disabled = true;
    clearTimeout(btn._copyTimer);
    btn._copyTimer = setTimeout(() => {
      btn.textContent = btn.dataset.origLabel || t("btnCopyLog");
      btn.disabled = false;
    }, 1800);
  }
}

if ($("btnCopyLog")) {
  $("btnCopyLog").addEventListener("click", () => {
    const el = $("agentTerminal");
    if (el) copyTextWithFeedback(el.textContent || "", $("btnCopyLog"));
  });
}

function bindInstallLogCopy(preId, wrapId, btnId) {
  const pre = $(preId);
  const wrap = $(wrapId);
  const btn = $(btnId);
  if (!pre || !wrap || !btn) return;
  const sync = () => {
    wrap.classList.toggle("hidden", pre.classList.contains("hidden"));
  };
  sync();
  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(sync).observe(pre, { attributes: true, attributeFilter: ["class"] });
  }
  btn.addEventListener("click", () => copyTextWithFeedback(pre.textContent || "", btn));
}
bindInstallLogCopy("settingsCliInstallLog", "settingsCliInstallLogWrap", "btnCopySettingsInstallLog");
bindInstallLogCopy("cliInstallLog", "cliInstallLogWrap", "btnCopyModalInstallLog");

$("btnClearLog").addEventListener("click", () => {
  resetTerminalView();
});

$("btnOpenGedcomSummary").addEventListener("click", () => {
  if (!state.activeTreeId || !state.activePersonXref) return;
  const url = `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/report.html`;
  openInAppViewer(url, `${t("gedcomCardPrefix")}${state.activePersonName}`, true);
});

async function selectPerson(xref) {
  if (!state.activeTreeId) return;
  state.activePersonXref = xref;
  stopPolling();
  document.querySelectorAll(".person-row").forEach((n) => {
    n.classList.toggle("active", n.dataset.xref === xref);
  });

  const data = await api(`/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(xref)}`);
  renderPersonWorkspace(data);
}


async function refreshActivePersonDataSilent() {
  if (!state.activeTreeId || !state.activePersonXref) return;
  try {
    const termText = $("agentTerminal") ? $("agentTerminal").textContent : "";
    const progressHidden = $("liveProgressBar") ? $("liveProgressBar").classList.contains("hidden") : true;
    const activeRunLabel = $("agentRunIdLabel") ? $("agentRunIdLabel").textContent : "";
    const data = await api(`/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}`);
    renderPersonWorkspace(data, { keepTerminal: true });
    if ($("agentTerminal") && termText) $("agentTerminal").textContent = termText;
    if ($("liveProgressBar") && !progressHidden) $("liveProgressBar").classList.remove("hidden");
    if ($("agentRunIdLabel") && activeRunLabel) $("agentRunIdLabel").textContent = activeRunLabel;
  } catch (_) {}
}

function renderPersonWorkspace(d, opts = {}) {
  const p = d.person;
  state.activePersonName = p.full_name || p.xref;
  state.currentCaseSummary = d.case_summary || {};
  $("emptyState").classList.add("hidden");
  $("personWorkspace").classList.remove("hidden");

  state.currentPersonDetail = d;
  state.currentQuickLinks = d.quick_links || [];
  state.showAllDbs = false;

  $("btnEditStandalone").classList.toggle("hidden", !d.is_standalone);
  $("btnOpenGedcomSummary").textContent = d.is_standalone ? t("btnSummaryCard") : t("btnGedcomCard");

  $("pFullName").textContent = p.full_name;
  $("pXref").textContent = d.is_standalone ? t("tagStandalone") : p.xref;
  $("pLivingTag").classList.toggle("hidden", !p.is_living);
  const dateBits = [
    `${t("lblBirth")}: ${fmtGedcomDate(p.birth_date)} (${p.birth_place || t("placeUnknown")})`,
    p.residence_place ? `${t("lblResidence")}: ${p.residence_place}` : "",
    p.marriage_date ? `${t("lblMarriage")}: ${fmtGedcomDate(p.marriage_date)}` : "",
    `${t("lblDeath")}: ${fmtGedcomDate(p.death_date)} (${p.death_place || "—"})`,
  ].filter(Boolean);
  $("pDates").textContent = dateBits.join(" · ");

  $("pBrickFlags").innerHTML = (d.brick_wall_flags || [])
    .map((f) => `<span class="pill-mini pill-warn">${esc(f)}</span>`)
    .join("");

  if ($("btnLinkRelative")) {
    $("btnLinkRelative").classList.toggle("hidden", !d.is_standalone);
  }
  const hasLinkedRelatives = Boolean(
    d.father || d.mother || (d.spouses && d.spouses.length) || (d.children && d.children.length) || (d.siblings && d.siblings.length)
  );
  const famLines = [];
  if (d.is_standalone && !hasLinkedRelatives) {
    if (p.residence_place) famLines.push(`<div><span class="muted">${esc(t("lblResidence"))}:</span> ${esc(p.residence_place)}</div>`);
    if (p.marriage_date || p.spouse_name) {
      famLines.push(`<div><span class="muted">${esc(t("lblMarriageSpouse"))}:</span> ${esc(p.spouse_name || "—")}${p.marriage_date ? ` (${esc(p.marriage_date)})` : ""}</div>`);
    }
    if (p.religion_ethnicity) famLines.push(`<div><span class="muted">${esc(t("lblReligion"))}:</span> ${esc(p.religion_ethnicity)}</div>`);
    if (!famLines.length) famLines.push(`<div class="muted">${esc(t("standaloneInfo"))}</div>`);
  } else {
    const fmtYrs = (obj) => {
      if (!obj) return "";
      const b = obj.birth_year || "?";
      const dd = obj.death_year || "";
      return dd ? `${b}–${dd}` : `${b}`;
    };
    const mkParentNode = (rel, role) => {
      if (!rel) {
        return `<div class="fam-node fam-missing"><span class="fam-role">${esc(role)}</span><span class="fam-name">${esc(t("famUnknownParent"))}</span></div>`;
      }
      return `<button type="button" class="fam-node fam-parent" onclick="selectPerson('${esc(rel.xref)}')"><span class="fam-role">${esc(role)}</span><span class="fam-name">${esc(rel.full_name)}</span><span class="fam-yrs">${esc(fmtYrs(rel))}</span></button>`;
    };
    const parentsRow = `<div class="fam-row fam-parents-row">${mkParentNode(d.father, t("lblFather"))}${mkParentNode(d.mother, t("lblMother"))}</div>`;
    const selfNode = `<div class="fam-node fam-self"><span class="fam-role">${esc(t("famSelfTag"))}</span><span class="fam-name">${esc(p.full_name)}</span><span class="fam-yrs">${esc(fmtYrs(p))}</span></div>`;
    const spousesHtml = (d.spouses || [])
      .map(
        (s) =>
          `<span class="fam-heart" aria-hidden="true">♥</span><button type="button" class="fam-node fam-spouse" onclick="selectPerson('${esc(s.xref)}')"><span class="fam-role">${esc(t("lblSpouse"))}</span><span class="fam-name">${esc(s.full_name)}</span><span class="fam-yrs">${esc(fmtYrs(s))}</span></button>`
      )
      .join("");
    const selfRow = `<div class="fam-row fam-self-row">${selfNode}${spousesHtml}</div>`;
    let childrenBlock = "";
    if ((d.children || []).length) {
      const chChips = d.children
        .map(
          (c) =>
            `<button type="button" class="fam-child-chip" onclick="selectPerson('${esc(c.xref)}')"><span>${esc(c.full_name)}</span><span class="fam-child-yr">${esc(c.birth_year || "?")}</span></button>`
        )
        .join("");
      childrenBlock = `<div class="fam-stem"></div><div class="fam-children-wrap"><div class="fam-children-label">${esc(t("lblChildren"))} (${d.children.length})</div><div class="fam-children-list">${chChips}</div></div>`;
    }
    let siblingsBlock = "";
    if ((d.siblings || []).length) {
      const sbChips = d.siblings
        .map(
          (sb) =>
            `<button type="button" class="fam-child-chip" onclick="selectPerson('${esc(sb.xref)}')"><span>${esc(sb.full_name)}</span><span class="fam-child-yr">${esc(sb.birth_year || "?")}</span></button>`
        )
        .join("");
      siblingsBlock = `<div class="fam-children-wrap" style="margin-top:6px;"><div class="fam-children-label">${esc(t("lblSiblings"))} (${d.siblings.length})</div><div class="fam-children-list">${sbChips}</div></div>`;
    }
    famLines.push(`<div class="fam-mini-tree">${parentsRow}<div class="fam-stem fam-stem-top"></div>${selfRow}${childrenBlock}${siblingsBlock}</div>`);
    if (d.is_standalone) {
      const metaBits = [];
      if (p.residence_place) metaBits.push(`${esc(t("lblResidence"))}: ${esc(p.residence_place)}`);
      if (p.religion_ethnicity) metaBits.push(`${esc(t("lblReligion"))}: ${esc(p.religion_ethnicity)}`);
      if (metaBits.length) famLines.push(`<div class="muted" style="margin-top:6px;font-size:12px;">${metaBits.join(" · ")}</div>`);
    }
  }
  $("pFamilyLinks").innerHTML = famLines.join("");
  syncQueueCurrentButton();

  // Geo-routing badges
  const geoLabels = (d.geo && d.geo.labels) || [];
  const geoBox = $("pGeoBadges");
  if (geoLabels.length) {
    geoBox.classList.remove("hidden");
    geoBox.innerHTML = geoLabels.map((lbl) => `<span class="geo-badge">🌍 ${esc(lbl)}</span>`).join("");
  } else {
    geoBox.classList.add("hidden");
    geoBox.innerHTML = "";
  }

  // Cyrillic + Latin/Polish clickable copy chips
  const cyrVars = d.name_variants || [];
  $("pVariants").innerHTML = cyrVars.length
    ? `<span class="chip-row-label">${esc(t("lblCyrillic"))}</span>` + cyrVars.map((v) => `<span class="chip chip-copy" title="${esc(t("copyChipTitle"))}" onclick="copyChipText(this, '${esc(v)}')">${esc(v)}</span>`).join("")
    : "";

  const latVars = d.latin_variants || [];
  const latBox = $("pLatinVariants");
  if (latVars.length) {
    latBox.classList.remove("hidden");
    latBox.innerHTML =
      `<span class="chip-row-label">${esc(t("lblLatin"))}</span>` +
      latVars.map((v) => `<span class="chip chip-copy chip-latin" title="${esc(t("copyChipTitle"))}" onclick="copyChipText(this, '${esc(v)}')">${esc(v)}</span>`).join("");
  } else {
    latBox.classList.add("hidden");
    latBox.innerHTML = "";
  }

  renderQuickLinks();

  if (p.notes && p.notes.trim()) {
    $("pNotesBox").classList.remove("hidden");
    $("pNotesText").textContent = p.notes;
  } else {
    $("pNotesBox").classList.add("hidden");
  }

  // GEDCOM attached media (OBJE)
  const gedMedia = (p.media || []).filter((m) => m && m.file);
  const gmBox = $("gedcomMediaBox");
  if (gmBox) {
    if (gedMedia.length) {
      gmBox.classList.remove("hidden");
      $("cntGedcomMedia").textContent = gedMedia.length;
      const artifactBySource = new Map();
      (d.artifacts || []).forEach((a) => {
        if (a.source_url) artifactBySource.set(a.source_url, a);
      });
      $("gedcomMediaList").innerHTML = gedMedia
        .map((m, idx) => {
          const isHttp = /^https?:\/\//i.test(m.file || "");
          const linkedArt = artifactBySource.get(m.file) || null;
          const badge = m.is_primary === "1"
            ? `<span class="pill-mini">${esc(t("gedMediaPrimary"))}</span>`
            : m.event
              ? `<span class="pill-mini pill-ok">${esc(t("gedMediaEvent"))}${esc(m.event)}</span>`
              : `<span class="pill-mini">${esc(t("gedMediaGeneric"))}</span>`;
          const title = m.title || (m.file.split(/[\\/]/).pop() || `Media #${idx + 1}`).slice(0, 60);
          const thumbClick = linkedArt ? `onclick="openOcrViewer('${esc(linkedArt.id)}')" title="${esc(t("ocrClickHint"))}"` : "";
          const thumbCls = linkedArt ? "gedcom-media-thumb gedcom-media-thumb-clickable" : "gedcom-media-thumb";
          return `
            <div class="gedcom-media-card">
              ${isHttp ? `<img class="${thumbCls}" src="${esc(m.file)}" alt="preview" ${thumbClick} onerror="this.outerHTML='<div class=\'gedcom-media-thumb-broken\' title=\''+this.dataset.errtip+'\'>🔒</div>'" data-errtip="${esc(t("gedMediaExpiredTip"))}">` : ""}
              <div class="gedcom-media-info">
                <div><strong>${esc(title)}</strong> ${badge}</div>
                <div class="gedcom-media-actions">
                  ${linkedArt
                    ? `<span class="pill-mini pill-ok">${esc(t("gedMediaInArt"))}</span>
                       <button type="button" class="btn btn-accent-outline btn-xs" onclick="openOcrViewer('${esc(linkedArt.id)}')">${esc(t("btnInspectShort"))}</button>`
                    : `<button type="button" class="btn btn-secondary btn-xs" onclick="importGedcomMedia(${idx}, false)">${esc(t("btnGedImport"))}</button>
                       <button type="button" class="btn btn-primary btn-xs" onclick="importGedcomMedia(${idx}, true)">${esc(t("btnGedImportOcr"))}</button>
                       ${isHttp ? `<a href="${esc(m.file)}" target="_blank" rel="noopener" class="btn btn-secondary btn-xs" style="text-decoration:none;">${esc(t("btnOpenSourceUrl"))}</a>` : ""}`}
                </div>
              </div>
            </div>
          `;
        })
        .join("");
    } else {
      gmBox.classList.add("hidden");
      $("gedcomMediaList").innerHTML = "";
    }
  }

  $("cntArtifacts").textContent = d.artifacts.length;
  const _artGroups = new Map();
  (d.artifacts || []).forEach((a) => {
    const gid = (a.group_id || "").trim();
    if (gid) {
      if (!_artGroups.has(gid)) _artGroups.set(gid, []);
      _artGroups.get(gid).push(a);
    }
  });
  const _renderedGroups = new Set();
  const _artBlocks = [];
  (d.artifacts || []).forEach((a) => {
    const gid = (a.group_id || "").trim();
    if (gid && (_artGroups.get(gid) || []).length >= 2) {
      if (_renderedGroups.has(gid)) return;
      _renderedGroups.add(gid);
      const pages = [..._artGroups.get(gid)].sort((x, y) => (x.page_num || 0) - (y.page_num || 0));
      const first = pages[0];
      const gTitle = first.group_title || first.title;
      const ocrCount = pages.filter((pg) => Boolean(pg.ocr_text)).length;
      const pagesHtml = pages
        .map((pg, idx) => {
          const isImg = pg.file_rel_path && /\.(png|jpe?g|webp|gif|bmp)$/i.test(pg.file_rel_path);
          const canOcr = pg.file_rel_path && /\.(png|jpe?g|webp|gif|bmp|tiff?|pdf)$/i.test(pg.file_rel_path);
          const fileUrl = pg.file_rel_path
            ? `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(p.xref)}/files/${pg.file_rel_path}`
            : "";
          return `
            <div class="artifact-page-tile">
              ${isImg
                ? `<img src="${esc(fileUrl)}" class="artifact-page-thumb" alt="page" title="${esc(t("ocrClickHint"))}" onclick="openOcrViewer('${esc(pg.id)}')">`
                : `<div class="artifact-page-thumb artifact-page-doc" onclick="${canOcr ? `openOcrViewer('${esc(pg.id)}')` : ""}">📄</div>`}
              <div class="artifact-page-meta">
                <span><strong>${esc(t("artPageShort"))} ${pg.page_num || idx + 1}</strong></span>
                ${pg.ocr_text ? `<span class="pill-mini pill-log-found">OCR</span>` : ""}
              </div>
              <div class="artifact-page-actions">
                ${canOcr ? `<button type="button" class="btn btn-secondary btn-xs" onclick="openOcrViewer('${esc(pg.id)}')" title="${esc(t("btnViewOcr"))}">👁</button>` : ""}
                ${canOcr ? `<button type="button" class="btn btn-accent-outline btn-xs" onclick="runArtifactOcr('${esc(pg.id)}')" title="${esc(t("btnRunOcr"))}">OCR</button>` : ""}
                <button type="button" class="btn btn-danger btn-xs" onclick="deleteArtifactItem('${esc(pg.id)}')" title="${esc(t("btnDeleteArtifactTitle"))}">✕</button>
              </div>
            </div>
          `;
        })
        .join("");
      _artBlocks.push(`
        <div class="artifact-card artifact-group-card">
          <div class="artifact-group-head">
            <div style="flex:1;min-width:0;">
              <div>
                <strong>📚 ${esc(gTitle)}</strong>
                <span class="pill-mini pill-ok">${pages.length} ${esc(t("artPagesCount"))}</span>
                <span class="pill-mini">${esc(first.artifact_type)}</span>
                <span class="pill-mini pill-ok">${esc(first.status)}</span>
                ${ocrCount ? `<span class="pill-mini pill-log-found">OCR: ${ocrCount}/${pages.length}</span>` : ""}
              </div>
              ${first.notes ? `<div class="muted" style="margin-top:4px;">${esc(first.notes)}</div>` : ""}
            </div>
            <button type="button" class="btn btn-danger btn-xs" title="${esc(t("btnDeleteGroup"))}" onclick="deleteArtifactGroup('${esc(gid)}')">✕ ${esc(t("btnDeleteGroup"))}</button>
          </div>
          <div class="artifact-pages-grid">${pagesHtml}</div>
        </div>
      `);
      return;
    }

    const isImg = a.file_rel_path && /\.(png|jpe?g|webp|gif|bmp)$/i.test(a.file_rel_path);
    const canOcr = a.file_rel_path && /\.(png|jpe?g|webp|gif|bmp|tiff?|pdf)$/i.test(a.file_rel_path);
    const fileUrl = a.file_rel_path
      ? `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(p.xref)}/files/${a.file_rel_path}`
      : "";
    const ocrBlock = a.ocr_text
      ? `<details class="ocr-details"><summary>${esc(t("ocrSummary"))} (${a.ocr_text.length} ${esc(t("ocrChars"))})</summary><pre class="ocr-pre">${esc(a.ocr_text)}</pre></details>`
      : "";
    _artBlocks.push(`
      <div class="artifact-card">
        <div style="flex:1;min-width:0;">
          <div><strong>${esc(a.title)}</strong> <span class="pill-mini">${esc(a.artifact_type)}</span> <span class="pill-mini pill-ok">${esc(a.status)}</span> ${a.ocr_text ? `<span class="pill-mini pill-log-found">${esc(t("pillOcrDone"))}</span>` : ""}</div>
          <div class="muted" style="margin-top:4px;">${esc(a.notes || "")}</div>
          <div style="margin-top:6px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            ${a.source_url ? `<a href="${esc(a.source_url)}" target="_blank" style="color:var(--accent);font-size:12px;">${esc(t("openLink"))}</a>` : ""}
            ${fileUrl ? `<a href="${esc(fileUrl)}" target="_blank" style="color:var(--accent);font-size:12px;">${esc(t("openFile"))}</a>` : ""}
            ${canOcr ? `<button type="button" class="btn btn-primary btn-xs" onclick="openOcrViewer('${esc(a.id)}')">${esc(t("btnViewOcr"))}</button>` : ""}
            ${canOcr ? `<button type="button" class="btn btn-accent-outline btn-xs" onclick="runArtifactOcr('${esc(a.id)}')">${esc(a.ocr_text ? t("btnRerunOcr") : t("btnRunOcr"))}</button>` : ""}
          </div>
          ${ocrBlock}
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-shrink:0;">
          ${isImg ? `<img src="${esc(fileUrl)}" class="artifact-thumb artifact-thumb-clickable" alt="preview" title="${esc(t("ocrClickHint"))}" onclick="openOcrViewer('${esc(a.id)}')">` : ""}
          <button class="btn btn-danger btn-xs" title="${esc(t("btnDeleteArtifactTitle"))}" onclick="deleteArtifactItem('${esc(a.id)}')">✕</button>
        </div>
      </div>
    `);
  });
  $("artifactsList").innerHTML = _artBlocks.length ? _artBlocks.join("") : `<div class="muted">${esc(t("noArtifacts"))}</div>`;

  // Place Cache hints banner
  const mpBox = $("pPlaceCacheBox");
  const matchedPlaces = d.matched_places || [];
  if (mpBox) {
    if (matchedPlaces.length) {
      mpBox.classList.remove("hidden");
      mpBox.innerHTML = matchedPlaces
        .map((mp) => {
          const bits = [];
          if (mp.parish) bits.push(`${esc(t("lblParishShort"))}<strong>${esc(mp.parish)}</strong>`);
          if (mp.uezd_region) bits.push(esc(mp.uezd_region));
          if (mp.archive_name) bits.push(`${esc(t("lblArchiveShort"))}<strong>${esc(mp.archive_name)}</strong>`);
          if (mp.fund_hint) bits.push(`${esc(t("lblFundsShort"))}${esc(mp.fund_hint)}`);
          if (mp.archive_email) bits.push(`✉ ${esc(mp.archive_email)}`);
          if (mp.archive_url) bits.push(`<a href="${esc(mp.archive_url)}" target="_blank" rel="noopener">${esc(t("lblCatalogLink"))}</a>`);
          return `<div class="place-cache-row"><span>🏛 <strong>${esc(mp.place_label)}</strong> → ${bits.join(" · ") || esc(t("savedInDir"))}</span></div>`;
        })
        .join("");
    } else {
      mpBox.classList.add("hidden");
      mpBox.innerHTML = "";
    }
  }

  // Tree Checklist ("Что внести в древо")
  renderTreeTodos(d.tree_todos || []);

  // Enhanced Search Logs with color-coded outcomes and clickable links
  const outcomeLabels = {
    found: { text: t("outFound"), cls: "pill-log-found" },
    partial: { text: t("outPartial"), cls: "pill-log-partial" },
    not_found: { text: t("outNotFound"), cls: "" },
    blocked: { text: t("outBlocked"), cls: "pill-log-blocked" },
    sent_request: { text: t("outSent"), cls: "pill-log-partial" },
  };
  $("cntLogs").textContent = d.search_logs.length;
  $("searchLogsList").innerHTML = d.search_logs.length
    ? d.search_logs
        .map((s) => {
          const om = outcomeLabels[s.outcome] || { text: s.outcome, cls: "" };
          const linkHtml = s.source_url
            ? ` <a href="${esc(s.source_url)}" target="_blank" rel="noopener" style="color:var(--accent);font-size:12px;">${esc(t("sourceLink"))}</a>`
            : "";
          return `
          <div class="log-card">
            <div>
              <strong>${esc(s.source_name)}</strong> <span class="pill-mini ${om.cls}">${esc(om.text)}</span>${s.is_new ? ` <span class="pill-mini pill-new">${esc(t("pillNew"))}</span>` : ""}${linkHtml}
              <div class="muted">${esc(s.query_text || "")} ${s.notes ? "· " + esc(s.notes) : ""}</div>
            </div>
            <div class="muted">${esc(fmtNiceDate(s.checked_at) || s.checked_at)}</div>
          </div>`;
        })
        .join("")
    : `<div class="muted">${esc(t("noLogs"))}</div>`;

  const activeRunning = (d.agent_runs || []).find((r) => r.status === "running");
  renderFamilyReportBox(d.case_files, d.case_summary, Boolean(activeRunning));
  renderCaseFiles(d.case_files);
  populateRunHistory(d.agent_runs);

  if ($("agentScopeMode").value === "lineage") {
    loadLineagePreview();
  }
  if (activeRunning) {
    $("runHistorySelect").value = activeRunning.id;
    startPolling(activeRunning.id);
  } else if (!opts.keepTerminal) {
    resetTerminalView();
  }
}

window.selectPerson = selectPerson;

/* ---------------- Tabs ---------------- */

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

/* ---------------- CLI Agent Runner & Live Visualization ---------------- */

function stopPolling() {
  if (state.runPollTimer) {
    clearInterval(state.runPollTimer);
    state.runPollTimer = null;
  }
  if (state.elapsedTimer) {
    clearInterval(state.elapsedTimer);
    state.elapsedTimer = null;
  }
}

function updateProgressUI(run, logMtime, logBytes) {
  const bar = $("liveProgressBar");
  bar.classList.remove("hidden", "done", "error", "stopped");
  const spinner = $("progressSpinner");

  const statusMap = {
    running: t("statusRunning"),
    completed: t("statusCompleted"),
    failed: t("statusFailed"),
    stopped: t("statusStopped"),
  };
  $("agentStatusBadge").textContent = statusMap[run.status] || run.status;

  if (run.status === "running") {
    spinner.classList.remove("hidden");
  } else {
    spinner.classList.add("hidden");
    if (run.status === "completed") bar.classList.add("done");
    else if (run.status === "failed") bar.classList.add("error");
    else bar.classList.add("stopped");
  }

  const startMs = Date.parse(run.started_at);
  state.runStartedAtMs = isNaN(startMs) ? Date.now() : startMs;
  const endMs = run.finished_at ? Date.parse(run.finished_at) : Date.now();
  $("agentElapsed").textContent = fmtDuration((endMs - state.runStartedAtMs) / 1000);

  if (logMtime) {
    const mtimeMs = Date.parse(logMtime);
    const agoSec = isNaN(mtimeMs) ? 0 : Math.max(0, Math.floor((Date.now() - mtimeMs) / 1000));
    $("agentActivity").textContent =
      run.status === "running"
        ? t("updatedAgo", { sec: agoSec })
        : `${t("finishedAt")}${fmtNiceDate(run.finished_at || logMtime)}`;
  }
  $("agentBytes").textContent = t("logSize", { kb: (logBytes / 1024).toFixed(1) });
}

async function pollRunOnce(runId) {
  if (!state.activeTreeId) return;
  try {
    const data = await api(`/api/trees/${state.activeTreeId}/runs/${runId}`);
    state.activeRunId = runId;
    $("agentRunIdLabel").textContent = runId;
    const term = $("agentTerminal");
    const wasAtBottom = term.scrollHeight - term.scrollTop - term.clientHeight < 40;
    term.textContent = data.log || "";
    if (wasAtBottom) term.scrollTop = term.scrollHeight;

    updateProgressUI(data.run, data.log_mtime, data.log_bytes || 0);
    const running = data.run.status === "running";
    if (data.case_files) {
      renderCaseFiles(data.case_files);
      renderFamilyReportBox(
        data.case_files,
        {
          ...state.currentCaseSummary,
          last_checked_at: data.run.finished_at || data.log_mtime,
        },
        running
      );
    }
    $("btnStopAgent").classList.toggle("hidden", !running);
    $("btnRunAgent").disabled = running;
    $("btnQuickTest").disabled = running;
    if ($("btnRefreshData")) $("btnRefreshData").disabled = running;
    if (!running) {
      stopPolling();
      if (state.activeTreeId === "_standalone") {
        loadStandalonePersons();
      } else {
        loadPersons();
      }
      refreshActivePersonDataSilent();
    }
  } catch (_) {
    stopPolling();
  }
}

function startPolling(runId) {
  stopPolling();
  state.activeRunId = runId;
  pollRunOnce(runId);
  state.runPollTimer = setInterval(() => pollRunOnce(runId), 1500);
  state.elapsedTimer = setInterval(() => {
    if (state.runStartedAtMs) {
      $("agentElapsed").textContent = fmtDuration((Date.now() - state.runStartedAtMs) / 1000);
    }
  }, 1000);
}

let _cliInstallTarget = "";
let _cliInstallTimer = null;

async function refreshSettingsCliStatus() {
  const badge = $("cfgCliStatusBadge");
  const btn = $("btnSettingsCliInstall");
  const cmd = ($("cfgCommand") && $("cfgCommand").value) || "";
  if (!badge || !btn) return;
  try {
    const chk = await api(`/api/cli-check?cmd=${encodeURIComponent(cmd)}`);
    _cliInstallTarget = chk.install_target || "";
    if (chk.ok) {
      badge.textContent = t("cliStatusOk").replace("{exe}", chk.executable || "");
      btn.classList.add("hidden");
    } else {
      badge.textContent = t("cliStatusMissing").replace("{exe}", chk.executable || "");
      if (chk.auto_install_supported) btn.classList.remove("hidden");
      else btn.classList.add("hidden");
    }
  } catch {
    badge.textContent = "";
    btn.classList.add("hidden");
  }
}

async function runOneClickCliInstall(target, logEl, btnEl) {
  if (!target) return;
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = t("cliInstalling");
  }
  if (logEl) {
    logEl.classList.remove("hidden");
    logEl.textContent = t("cliInstalling");
  }
  try {
    await api("/api/cli-install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target }),
    });
    if (_cliInstallTimer) clearInterval(_cliInstallTimer);
    _cliInstallTimer = setInterval(async () => {
      try {
        const st = await api("/api/cli-install/status");
        if (logEl && Array.isArray(st.log)) {
          logEl.textContent = st.log.join("\n");
          logEl.scrollTop = logEl.scrollHeight;
        }
        if (!st.running) {
          clearInterval(_cliInstallTimer);
          _cliInstallTimer = null;
          if (btnEl) {
            btnEl.disabled = false;
            btnEl.textContent = t("btnCliInstall");
          }
          if (st.status === "completed") {
            if (logEl) logEl.textContent += "\n" + t("cliInstallDone");
            refreshSettingsCliStatus();
          } else if (st.status === "failed") {
            if (logEl) logEl.textContent += "\n" + t("cliInstallFail").replace("{err}", st.error || "");
          }
        }
      } catch {
        clearInterval(_cliInstallTimer);
        _cliInstallTimer = null;
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.textContent = t("btnCliInstall");
        }
      }
    }, 1200);
  } catch (err) {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = t("btnCliInstall");
    }
    if (logEl) logEl.textContent = t("cliInstallFail").replace("{err}", err.message || err);
  }
}

async function ensureCliReady() {
  try {
    const chk = await api("/api/cli-check");
    if (chk.ok) return true;
    const exe = chk.executable || "agy";
    _cliInstallTarget = chk.install_target || "";
    $("cliMissingBody").textContent = t("cliMissingText").replace("{exe}", exe);
    if (chk.installed && chk.installed.length) {
      $("cliMissingInstalled").textContent =
        t("cliMissingFoundOther").replace("{list}", chk.installed.join(", ")) + " " + t("cliMissingTip");
    } else {
      $("cliMissingInstalled").textContent = t("cliMissingTip");
    }
    const instBtn = $("btnCliMissingInstall");
    const logEl = $("cliInstallLog");
    if (logEl) {
      logEl.classList.add("hidden");
      logEl.textContent = "";
    }
    if (instBtn) {
      if (chk.auto_install_supported) instBtn.classList.remove("hidden");
      else instBtn.classList.add("hidden");
    }
    $("modalCliMissing").classList.remove("hidden");
    return false;
  } catch {
    return true;
  }
}

if ($("btnCliMissingInstall")) {
  $("btnCliMissingInstall").addEventListener("click", () => {
    runOneClickCliInstall(_cliInstallTarget, $("cliInstallLog"), $("btnCliMissingInstall"));
  });
}
if ($("btnSettingsCliInstall")) {
  $("btnSettingsCliInstall").addEventListener("click", () => {
    runOneClickCliInstall(_cliInstallTarget, $("settingsCliInstallLog"), $("btnSettingsCliInstall"));
  });
}
if ($("cfgPreset")) {
  $("cfgPreset").addEventListener("change", () => setTimeout(refreshSettingsCliStatus, 50));
}
if ($("cfgCommand")) {
  $("cfgCommand").addEventListener("blur", () => refreshSettingsCliStatus());
}
if ($("btnOpenSettings")) {
  $("btnOpenSettings").addEventListener("click", () => setTimeout(refreshSettingsCliStatus, 100));
}

$("btnCliMissingSettings").addEventListener("click", () => {
  closeModals();
  if ($("btnOpenSettings")) $("btnOpenSettings").click();
  else $("modalSettings").classList.remove("hidden");
});

async function triggerRun(quickTest, refreshMode = false) {
  if (!state.activeTreeId || !state.activePersonXref) return;
  if (!(await ensureCliReady())) return;
  const scope = getScopePayload();
  const data = await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/agent-run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        research_goal: $("agentGoal").value.trim(),
        quick_test: quickTest,
        refresh_mode: refreshMode,
        ...scope,
      }),
    }
  );
  if (!quickTest) renderFamilyReportBox(state.currentCaseFiles, state.currentCaseSummary, true);
  startPolling(data.run.id);
}

$("btnRunAgent").addEventListener("click", () => {
  if (!state.activeTreeId || !state.activePersonXref) return;
  $("modalSearchConfirm").classList.remove("hidden");
});
$("btnSearchConfirmYes").addEventListener("click", () => {
  closeModals();
  triggerRun(false, false);
});
$("btnSearchConfirmNo").addEventListener("click", () => {
  closeModals();
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "artifacts"));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-artifacts"));
  const panel = $("tab-artifacts");
  if (panel) panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
});
$("btnQuickTest").addEventListener("click", () => triggerRun(true, false));
$("btnRefreshData").addEventListener("click", () => {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "agent"));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-agent"));
  triggerRun(false, true);
});

$("btnStopAgent").addEventListener("click", async () => {
  if (!state.activeTreeId || !state.activeRunId) return;
  await api(`/api/trees/${state.activeTreeId}/runs/${state.activeRunId}/stop`, { method: "POST" });
  pollRunOnce(state.activeRunId);
});

$("btnCopyPrompt").addEventListener("click", async () => {
  if (!state.activeTreeId || !state.activePersonXref) return;
  const scope = getScopePayload();
  const data = await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/prompt-preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        research_goal: $("agentGoal").value.trim(),
        ...scope,
      }),
    }
  );
  await navigator.clipboard.writeText(data.prompt);
  $("liveProgressBar").classList.remove("hidden");
  $("progressSpinner").classList.add("hidden");
  $("agentStatusBadge").textContent = t("statusPromptCopied");
});

/* ---------------- Artifacts, Search Logs & Letters ---------------- */

function _updateArtMultiBar() {
  const inp = $("artFile");
  const bar = $("artMultiBar");
  if (!inp || !bar) return;
  const files = Array.from(inp.files || []).sort((a, b) =>
    a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })
  );
  if (files.length >= 2) {
    bar.classList.remove("hidden");
    $("artMultiCount").textContent = `${t("artMultiSelected")}${files.length}`;
    const preview = files.slice(0, 3).map((f) => f.name).join(", ") + (files.length > 3 ? ` … (+${files.length - 3})` : "");
    $("artMultiNames").textContent = preview;
    if ($("artTitle") && !$("artTitle").value.trim()) {
      const firstStem = files[0].name.replace(/\.[^.]+$/, "").replace(/[_\s-]+0?1$/, "").replace(/_/g, " ").trim();
      if (firstStem) $("artTitle").value = firstStem;
    }
  } else {
    bar.classList.add("hidden");
    if (files.length === 1 && $("artTitle") && !$("artTitle").value.trim()) {
      const stem = files[0].name.replace(/\.[^.]+$/, "").replace(/_/g, " ").trim();
      if (stem) $("artTitle").value = stem;
    }
  }
}

if ($("artFile")) {
  $("artFile").addEventListener("change", _updateArtMultiBar);
}

$("artifactForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.activeTreeId || !state.activePersonXref) return;
  const fd = new FormData();
  fd.append("title", $("artTitle").value.trim());
  fd.append("artifact_type", $("artType").value);
  fd.append("status", $("artStatus").value);
  fd.append("source_url", $("artUrl").value.trim());
  fd.append("notes", $("artNotes").value.trim());
  const grpChk = $("artGroupAsSingle");
  fd.append("group_as_single", grpChk && grpChk.checked ? "true" : "false");
  const files = Array.from(($("artFile") && $("artFile").files) || []).sort((a, b) =>
    a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })
  );
  files.forEach((f) => fd.append("files", f));

  await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/artifacts`,
    { method: "POST", body: fd }
  );
  $("artifactForm").reset();
  if ($("artGroupAsSingle")) $("artGroupAsSingle").checked = true;
  if ($("artMultiBar")) $("artMultiBar").classList.add("hidden");
  await selectPerson(state.activePersonXref);
  await loadPersons();
});

window.deleteArtifactItem = async function (artifactId) {
  if (!state.activeTreeId) return;
  await api(`/api/trees/${state.activeTreeId}/artifacts/${artifactId}`, { method: "DELETE" });
  await selectPerson(state.activePersonXref);
  await loadPersons();
};

window.deleteArtifactGroup = async function (groupId) {
  if (!state.activeTreeId || !groupId) return;
  if (!confirm(t("confirmDeleteGroup"))) return;
  await api(`/api/trees/${state.activeTreeId}/artifact-groups/${encodeURIComponent(groupId)}`, { method: "DELETE" });
  await selectPerson(state.activePersonXref);
  await loadPersons();
};

$("searchLogForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.activeTreeId || !state.activePersonXref) return;
  await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/search-log`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_name: $("logSource").value.trim(),
        query_text: $("logQuery").value.trim(),
        outcome: $("logOutcome").value,
        notes: $("logNotes").value.trim(),
      }),
    }
  );
  $("searchLogForm").reset();
  await selectPerson(state.activePersonXref);
  await loadPersons();
});

$("btnGenLetter").addEventListener("click", async () => {
  if (!state.activeTreeId || !state.activePersonXref) return;
  const data = await api(
    `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/archive-letter`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ archive_name: $("letterArchiveName").value.trim() || t("defaultArchiveName") }),
    }
  );
  $("letterOutput").value = data.letter;
});

$("btnCopyLetter").addEventListener("click", async () => {
  if (!$("letterOutput").value) return;
  await navigator.clipboard.writeText($("letterOutput").value);
});

$("btnSaveLetterWord").addEventListener("click", async () => {
  const txt = $("letterOutput").value.trim();
  if (!txt) return;
  const arch = $("letterArchiveName").value.trim() || t("archiveQueryDefault");
  const title = `${arch} — ${state.activePersonName || "предок"}`;
  const safeBase = `pismo_${state.activePersonXref || "archive"}`.replace(/[^a-zA-Z0-9_-]+/g, "_");
  await downloadAsWord(title, txt, safeBase);
});

// startup handled by initApp()


/* ---------------- Geo-Routed Quick Links & Copyable Translit Chips ---------------- */

window.copyChipText = async function (el, txt) {
  try {
    await navigator.clipboard.writeText(txt);
    const orig = el.textContent;
    el.textContent = "✓ " + orig;
    setTimeout(() => { el.textContent = orig; }, 900);
  } catch (_) {}
};

function renderQuickLinks() {
  const allLinks = state.currentQuickLinks || [];
  const matched = allLinks.filter((l) => l.matched !== false);
  const extraCount = allLinks.length - matched.length;
  const toShow = state.showAllDbs ? allLinks : matched;

  const btn = $("btnToggleAllDbs");
  if (btn) {
    if (extraCount <= 0) {
      btn.classList.add("hidden");
    } else {
      btn.classList.remove("hidden");
      btn.textContent = state.showAllDbs ? t("btnOnlyRegion") : `${t("btnShowAllDbs")} (+${extraCount})`;
    }
  }

  $("pQuickLinks").innerHTML = toShow
    .map((l) => {
      const cls = l.matched === false ? "quick-link-extra" : "";
      const copyAttr = l.copy_text ? ` onclick="if(navigator.clipboard) navigator.clipboard.writeText('${esc(l.copy_text)}').catch(()=>{})"` : "";
      const tipText = l.tooltip_key ? t(l.tooltip_key) : (l.tooltip || "");
      const tipAttr = tipText ? ` title="${esc(tipText)}" data-tooltip="${esc(tipText)}"` : "";
      return `<a class="${cls}" href="${esc(l.url)}" target="_blank" rel="noopener"${copyAttr}${tipAttr}>🔍 ${esc(l.source)}</a>`;
    })
    .join("");
}

if ($("btnToggleAllDbs")) {
  $("btnToggleAllDbs").addEventListener("click", () => {
    state.showAllDbs = !state.showAllDbs;
    renderQuickLinks();
  });
}

/* ---------------- Standalone Persons (Bottom-Left Sidebar) ---------------- */

async function loadStandalonePersons() {
  const q = $("standaloneSearch") ? $("standaloneSearch").value.trim() : "";
  const params = q ? `?q=${encodeURIComponent(q)}` : "";
  const data = await api(`/api/standalone/persons${params}`);
  state.standalonePersons = data.items || [];
  renderStandaloneList();
}

function renderStandaloneList() {
  const el = $("standaloneList");
  if (!el) return;
  if (!state.standalonePersons.length) {
    el.innerHTML = `<div class="muted" style="padding:6px;">${esc(t("standaloneEmptyHint"))}</div>`;
    return;
  }
  el.innerHTML = state.standalonePersons
    .map((p) => {
      const active = state.activeTreeId === "_standalone" && state.activePersonXref === p.xref ? "active" : "";
      const yrs = `${p.birth_year || "?"}–${p.death_year || "?"}`;
      const plc = p.birth_place || p.residence_place || p.death_place || t("placeNotSpecified");
      return `
        <div class="standalone-item ${active}" data-xref="${esc(p.xref)}">
          <div class="standalone-item-name">👤 ${formatPersonNameWithBiggerSurname(p)}</div>
          <div class="standalone-item-sub">${esc(yrs)} · ${esc(plc)}</div>
          <div class="standalone-item-actions">
            ${p.is_researched ? '<span class="pill-mini pill-ok">✓ проверено</span>' : ""}
            <button class="btn btn-secondary btn-xs" onclick="event.stopPropagation(); openEditStandaloneByXref('${esc(p.xref)}')">✎</button>
            <button class="btn btn-danger btn-xs" title="${esc(t("btnDeleteStandaloneTitle"))}" onclick="event.stopPropagation(); deleteStandaloneConfirm('${esc(p.xref)}', '${esc(p.full_name)}')">✕</button>
          </div>
        </div>
      `;
    })
    .join("");

  el.querySelectorAll(".standalone-item").forEach((node) => {
    node.addEventListener("click", () => selectStandalonePerson(node.dataset.xref));
  });
  if (state.activeTreeId === "_standalone") {
    renderStandaloneMiddleColumn();
  }
}

async function selectStandalonePerson(xref) {
  state.activeTreeId = "_standalone";
  state.activePersonXref = xref;
  stopPolling();
  renderTreeList();
  renderStandaloneList();
  $("activeTreeBanner").textContent = t("bannerStandalone");
  if ($("btnOpenAnchors")) $("btnOpenAnchors").classList.add("hidden");
  renderStandaloneMiddleColumn();
  const data = await api(`/api/trees/_standalone/persons/${encodeURIComponent(xref)}`);
  renderPersonWorkspace(data);
}

function fillStandaloneModal(p) {
  $("spEditXref").value = p ? (p.xref || "") : "";
  $("modalStandaloneTitle").textContent = p ? t("modalStandaloneEdit") : t("modalStandaloneAdd");
  $("btnSaveStandalone").textContent = p ? t("btnSaveChanges") : t("btnSaveStandalone");
  $("spSurname").value = p ? (p.surname || "") : "";
  $("spMaidenSurname").value = p ? (p.maiden_surname || "") : "";
  // Extract first name if patronymic is stored separately
  let givenOnly = p ? (p.given_name || "") : "";
  const patr = p ? (p.patronymic || "") : "";
  if (patr && givenOnly.endsWith(" " + patr)) {
    givenOnly = givenOnly.slice(0, -(patr.length + 1));
  }
  $("spGivenName").value = givenOnly;
  $("spPatronymic").value = patr;
  $("spSex").value = p ? (p.sex || "") : "";
  $("spBirthDate").value = p ? (p.birth_date || "") : "";
  $("spBirthPlace").value = p ? (p.birth_place || "") : "";
  $("spResidencePlace").value = p ? (p.residence_place || "") : "";
  $("spMarriageDate").value = p ? (p.marriage_date || "") : "";
  $("spSpouseName").value = p ? (p.spouse_name || "") : "";
  $("spDeathDate").value = p ? (p.death_date || "") : "";
  $("spDeathPlace").value = p ? (p.death_place || "") : "";
  $("spReligion").value = p ? (p.religion_ethnicity || "") : "";
  $("spNotes").value = p ? (p.notes || "") : "";
  if ($("spFiles")) $("spFiles").value = "";
  if ($("spFilesList")) {
    $("spFilesList").innerHTML = "";
    $("spFilesList").classList.add("hidden");
  }
  $("modalStandalonePerson").classList.remove("hidden");
}

$("btnOpenAddPerson").addEventListener("click", () => fillStandaloneModal(null));
$("btnEditStandalone").addEventListener("click", () => {
  if (state.currentPersonDetail && state.currentPersonDetail.is_standalone) {
    fillStandaloneModal(state.currentPersonDetail.person);
  }
});

window.openEditStandaloneByXref = function (xref) {
  const p = state.standalonePersons.find((x) => x.xref === xref);
  if (p) fillStandaloneModal(p);
};

window.deleteStandaloneConfirm = async function (xref, name) {
  if (!confirm(`${t("confirmDeleteStandalone")} («${name}»)`)) return;
  await api(`/api/standalone/persons/${encodeURIComponent(xref)}`, { method: "DELETE" });
  if (state.activeTreeId === "_standalone" && state.activePersonXref === xref) {
    state.activePersonXref = null;
    $("personWorkspace").classList.add("hidden");
    $("emptyState").classList.remove("hidden");
  }
  await loadStandalonePersons();
};

$("standalonePersonForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    surname: $("spSurname").value.trim(),
    maiden_surname: $("spMaidenSurname").value.trim(),
    given_name: $("spGivenName").value.trim(),
    patronymic: $("spPatronymic").value.trim(),
    sex: $("spSex").value,
    birth_date: $("spBirthDate").value.trim(),
    birth_place: $("spBirthPlace").value.trim(),
    residence_place: $("spResidencePlace").value.trim(),
    marriage_date: $("spMarriageDate").value.trim(),
    spouse_name: $("spSpouseName").value.trim(),
    death_date: $("spDeathDate").value.trim(),
    death_place: $("spDeathPlace").value.trim(),
    religion_ethnicity: $("spReligion").value.trim(),
    notes: $("spNotes").value.trim(),
  };
  if (!payload.surname && !payload.given_name && !payload.maiden_surname) {
    alert(t("alertNeedName"));
    return;
  }
  const editXref = $("spEditXref").value.trim();
  let res;
  if (editXref) {
    res = await api(`/api/standalone/persons/${encodeURIComponent(editXref)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } else {
    res = await api("/api/standalone/persons", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }
  const filesInput = $("spFiles");
  const selectedFiles = filesInput && filesInput.files ? Array.from(filesInput.files) : [];
  if (selectedFiles.length > 0) {
    const submitBtn = $("btnSaveStandalone");
    const prevBtnText = submitBtn ? submitBtn.textContent : "";
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = t("spUploadingFiles");
    }
    try {
      for (const f of selectedFiles) {
        const fd = new FormData();
        const stem = f.name.replace(/\.[^.]+$/, "") || f.name;
        fd.append("title", stem);
        fd.append("artifact_type", "document");
        fd.append("source_url", "");
        fd.append("status", "single-source");
        fd.append("notes", t("uploadedFromCardNote"));
        fd.append("file", f);
        await api(`/api/trees/_standalone/persons/${encodeURIComponent(res.person.xref)}/artifacts`, {
          method: "POST",
          body: fd,
        });
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = prevBtnText;
      }
    }
  }
  closeModals();
  await loadStandalonePersons();
  await selectStandalonePerson(res.person.xref);
});

if ($("spFiles")) {
  $("spFiles").addEventListener("change", () => {
    const listEl = $("spFilesList");
    if (!listEl) return;
    const files = Array.from($("spFiles").files || []);
    if (!files.length) {
      listEl.innerHTML = "";
      listEl.classList.add("hidden");
      return;
    }
    listEl.innerHTML = files
      .map((f) => `<span class="sp-file-chip">📎 ${esc(f.name)}</span>`)
      .join("");
    listEl.classList.remove("hidden");
  });
}

let standaloneDebounce = null;
if ($("standaloneSearch")) {
  $("standaloneSearch").addEventListener("input", () => {
    clearTimeout(standaloneDebounce);
    standaloneDebounce = setTimeout(loadStandalonePersons, 200);
  });
}

// standalone loaded by initApp()


/* ---------------- Main Couple (Husband & Wife) Anchors Modal ---------------- */

let currentAnchorsObj = { husband: null, wife: null };

async function fetchAnchorSelect(selectId, query, selectedXref, pinnedPerson) {
  if (!state.activeTreeId || state.activeTreeId === "_standalone") return;
  const params = new URLSearchParams({ include_living: "true", limit: "120", q: (query || "").trim() });
  const res = await api(`/api/trees/${state.activeTreeId}/persons?${params}`);
  const items = res.items || [];
  const merged = [];
  const seen = new Set();
  if (pinnedPerson && pinnedPerson.xref) {
    merged.push(pinnedPerson);
    seen.add(pinnedPerson.xref);
  }
  for (const p of items) {
    if (!seen.has(p.xref)) {
      merged.push(p);
      seen.add(p.xref);
    }
  }
  const sel = $(selectId);
  const opts = [`<option value="">${esc(t("optNone"))}</option>`].concat(
    merged.map((p) => {
      const yrs = p.birth_year ? ` (${p.birth_year})` : "";
      const selAttr = p.xref === selectedXref ? "selected" : "";
      return `<option value="${esc(p.xref)}" ${selAttr}>${esc(p.full_name)}${esc(yrs)} [${esc(p.xref)}]</option>`;
    })
  );
  sel.innerHTML = opts.join("");
}

if ($("btnOpenAnchors")) {
  $("btnOpenAnchors").addEventListener("click", async () => {
    if (!state.activeTreeId || state.activeTreeId === "_standalone") return;
    const ancRes = await api(`/api/trees/${state.activeTreeId}/anchors`);
    const anc = ancRes.anchors || {};
    currentAnchorsObj = { husband: anc.husband || null, wife: anc.wife || null };
    $("anchorHusbandSearch").value = "";
    $("anchorWifeSearch").value = "";
    await Promise.all([
      fetchAnchorSelect("anchorHusbandSelect", "", anc.husband_xref || "", anc.husband),
      fetchAnchorSelect("anchorWifeSelect", "", anc.wife_xref || "", anc.wife),
    ]);
    $("modalAnchors").classList.remove("hidden");
  });
}

let ancHSub = null;
let ancWSub = null;
if ($("anchorHusbandSearch")) {
  $("anchorHusbandSearch").addEventListener("input", (e) => {
    clearTimeout(ancHSub);
    ancHSub = setTimeout(() => {
      fetchAnchorSelect("anchorHusbandSelect", e.target.value, $("anchorHusbandSelect").value, currentAnchorsObj.husband);
    }, 200);
  });
}
if ($("anchorWifeSearch")) {
  $("anchorWifeSearch").addEventListener("input", (e) => {
    clearTimeout(ancWSub);
    ancWSub = setTimeout(() => {
      fetchAnchorSelect("anchorWifeSelect", e.target.value, $("anchorWifeSelect").value, currentAnchorsObj.wife);
    }, 200);
  });
}

if ($("anchorsForm")) {
  $("anchorsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeTreeId || state.activeTreeId === "_standalone") return;
    await api(`/api/trees/${state.activeTreeId}/anchors`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        husband_xref: $("anchorHusbandSelect").value || null,
        wife_xref: $("anchorWifeSelect").value || null,
      }),
    });
    closeModals();
    await loadPersons();
  });
}


/* ---------------- v0.8.0: Safe GEDCOM Reimport with Auto-Backup ---------------- */

window.openReimportModal = function (treeId, treeName) {
  $("reimportTreeId").value = treeId;
  $("reimportTreeLabel").textContent = `${t("bannerTreePrefix")}${treeName}`;
  $("reimportTreeFile").value = "";
  $("modalReimport").classList.remove("hidden");
};

if ($("reimportTreeForm")) {
  $("reimportTreeForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const treeId = $("reimportTreeId").value;
    const file = $("reimportTreeFile").files[0];
    if (!treeId || !file) return;
    const fd = new FormData();
    fd.append("file", file);
    const data = await api(`/api/trees/${treeId}/reimport`, { method: "POST", body: fd });
    closeModals();
    const st = (data.tree && data.tree.reimport_stats) || {};
    const msg = [
      t("reimportUpdated", { count: data.tree.person_count }),
      `${t("reimportPreserved", { preserved: st.preserved_cases || 0 })}${st.remapped_cases ? t("reimportRemapped", { remapped: st.remapped_cases }) : ""}.`,
      st.backup_file ? t("reimportBackup", { file: st.backup_file }) : "",
    ].filter(Boolean).join("\n");
    alert(msg);
    await loadTrees();
    if (state.activeTreeId === treeId) {
      await loadPersons();
      if (state.activePersonXref) {
        try { await selectPerson(state.activePersonXref); } catch (_) {}
      }
    }
  });
}

/* ---------------- v0.8.0: Tree Checklist ("Что внести в древо") ---------------- */

function renderTreeTodos(todos) {
  const list = todos || [];
  const openCount = list.filter((td) => !td.is_done).length;
  if ($("cntTodos")) $("cntTodos").textContent = openCount > 0 ? `${openCount}/${list.length}` : String(list.length);

  const jumpBtn = $("btnJumpTodos");
  if (jumpBtn) {
    if (openCount > 0) {
      jumpBtn.classList.remove("hidden");
      jumpBtn.textContent = `${t("btnJumpTodosPrefix")}${openCount} →`;
    } else {
      jumpBtn.classList.add("hidden");
    }
  }

  const el = $("treeTodosList");
  if (!el) return;
  if (!list.length) {
    el.innerHTML = `<div class="muted">${esc(t("todosEmpty"))}</div>`;
    return;
  }
  el.innerHTML = list
    .map((td) => {
      const doneCls = td.is_done ? "todo-done" : "";
      const checkedAttr = td.is_done ? "checked" : "";
      const linkHtml = td.source_url
        ? `<a href="${esc(td.source_url)}" target="_blank" rel="noopener">🔗 ${esc(td.source_ref || t("sourceLink"))}</a>`
        : td.source_ref
          ? `<span>${esc(td.source_ref)}</span>`
          : "";
      return `
        <div class="todo-item ${doneCls}">
          <div class="todo-left">
            <input type="checkbox" ${checkedAttr} onchange="toggleTreeTodoItem('${esc(td.id)}', this.checked)" title="${esc(t("todoCheckTitle"))}">
            <div>
              <div class="todo-text">${td.is_new ? `<span class="pill-mini pill-new">${esc(t("pillNew"))}</span> ` : ""}${esc(td.text)}</div>
              <div class="todo-meta">
                <span class="pill-mini">${esc(td.confidence || "single-source")}</span>
                ${linkHtml}
                ${td.is_done && td.done_at ? `<span>${esc(t("todoDoneAt"))}${esc(fmtNiceDate(td.done_at))}</span>` : ""}
              </div>
            </div>
          </div>
          <button type="button" class="btn btn-danger btn-xs" onclick="deleteTreeTodoItem('${esc(td.id)}')" title="${esc(t("deleteTodoTitle"))}">✕</button>
        </div>
      `;
    })
    .join("");
}

if ($("btnJumpTodos")) {
  $("btnJumpTodos").addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "todos"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-todos"));
  });
}

if ($("treeTodoForm")) {
  $("treeTodoForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeTreeId || !state.activePersonXref) return;
    await api(`/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/todos`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: $("todoText").value.trim(),
        source_ref: $("todoSource").value.trim(),
        source_url: $("todoUrl").value.trim(),
        confidence: $("todoConfidence").value,
      }),
    });
    $("treeTodoForm").reset();
    await selectPerson(state.activePersonXref);
    await loadPersons();
  });
}

window.toggleTreeTodoItem = async function (todoId, isDone) {
  if (!state.activeTreeId) return;
  await api(`/api/trees/${state.activeTreeId}/todos/${encodeURIComponent(todoId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_done: Boolean(isDone) }),
  });
  await selectPerson(state.activePersonXref);
  await loadPersons();
};

window.deleteTreeTodoItem = async function (todoId) {
  if (!state.activeTreeId) return;
  await api(`/api/trees/${state.activeTreeId}/todos/${encodeURIComponent(todoId)}`, { method: "DELETE" });
  await selectPerson(state.activePersonXref);
  await loadPersons();
};

/* ---------------- v0.8.0: Data Backups ---------------- */

function fmtBytes(n) {
  const num = Number(n || 0);
  if (num < 1024) return `${num} ${t("sizeB")}`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} ${t("sizeKB")}`;
  return `${(num / (1024 * 1024)).toFixed(2)} ${t("sizeMB")}`;
}

async function loadBackupsList() {
  const el = $("backupsList");
  if (!el) return;
  try {
    const data = await api("/api/backups");
    const items = data.backups || [];
    if (!items.length) {
      el.innerHTML = `<div class="muted" style="font-size:12px;">${esc(t("noBackups"))}</div>`;
      return;
    }
    el.innerHTML = items
      .map(
        (b) => `
        <div class="backup-row">
          <div><strong>${esc(b.filename)}</strong> <span class="muted">(${esc(fmtBytes(b.size))})</span></div>
          <a class="btn btn-secondary btn-xs" href="/api/backups/${encodeURIComponent(b.filename)}">${esc(t("btnDownload"))}</a>
        </div>`
      )
      .join("");
  } catch (_) {
    el.innerHTML = `<div class="muted">${esc(t("backupsLoadErr"))}</div>`;
  }
}

if ($("btnCreateBackupNow")) {
  $("btnCreateBackupNow").addEventListener("click", async () => {
    const btn = $("btnCreateBackupNow");
    btn.disabled = true;
    btn.textContent = t("creatingBackup");
    try {
      await api("/api/backups", { method: "POST" });
      await loadBackupsList();
    } finally {
      btn.disabled = false;
      btn.textContent = t("btnBackupNow");
    }
  });
}

/* ---------------- v0.8.0: Place -> Parish / Archive Cache Modal ---------------- */

let placeCacheItems = [];

function resetPlaceCacheForm(prefillPlace = "") {
  if (!$("placeCacheForm")) return;
  $("placeCacheForm").reset();
  $("pcEditId").value = "";
  $("pcLabel").value = prefillPlace || "";
  $("btnSavePlaceCache").textContent = t("btnSavePlace");
  $("btnResetPlaceForm").classList.add("hidden");
}

async function loadPlaceCacheList() {
  const el = $("placeCacheList");
  if (!el) return;
  const data = await api("/api/place-cache");
  placeCacheItems = data.items || [];
  if (!placeCacheItems.length) {
    el.innerHTML = `<div class="muted" style="font-size:12.5px;">${esc(t("noPlaces"))}</div>`;
    return;
  }
  el.innerHTML = placeCacheItems
    .map((it) => {
      const details = [
        it.parish ? `${t("lblParishShort")}${it.parish}` : "",
        it.uezd_region || "",
        it.archive_name ? `${t("lblArchiveShort")}${it.archive_name}` : "",
        it.fund_hint ? `${t("lblFundsShort")}${it.fund_hint}` : "",
        it.archive_email ? `✉ ${it.archive_email}` : "",
        it.notes || "",
      ].filter(Boolean);
      return `
        <div class="place-cache-card">
          <div>
            <div><strong>${esc(it.place_label)}</strong> ${it.auto_discovered ? `<span class="pill-mini">${esc(t("pillAuto"))}</span>` : ""}</div>
            <div class="muted" style="margin-top:2px;">${esc(details.join(" · "))}</div>
          </div>
          <div style="display:flex;gap:4px;flex-shrink:0;">
            <button type="button" class="btn btn-secondary btn-xs" onclick="editPlaceCacheItem('${esc(it.id)}')">✎</button>
            <button type="button" class="btn btn-danger btn-xs" onclick="deletePlaceCacheItem('${esc(it.id)}')">✕</button>
          </div>
        </div>
      `;
    })
    .join("");
}

window.editPlaceCacheItem = function (id) {
  const it = placeCacheItems.find((x) => x.id === id);
  if (!it) return;
  $("pcEditId").value = it.id;
  $("pcLabel").value = it.place_label || "";
  $("pcParish").value = it.parish || "";
  $("pcRegion").value = it.uezd_region || "";
  $("pcArchive").value = it.archive_name || "";
  $("pcFund").value = it.fund_hint || "";
  $("pcEmail").value = it.archive_email || "";
  $("pcUrl").value = it.archive_url || "";
  $("pcNotes").value = it.notes || "";
  $("btnSavePlaceCache").textContent = t("btnSaveChanges");
  $("btnResetPlaceForm").classList.remove("hidden");
};

window.deletePlaceCacheItem = async function (id) {
  await api(`/api/place-cache/${encodeURIComponent(id)}`, { method: "DELETE" });
  await loadPlaceCacheList();
  if (state.activePersonXref) await selectPerson(state.activePersonXref);
};

async function openPlaceCacheModal(prefillPlace = "") {
  resetPlaceCacheForm(prefillPlace);
  $("modalPlaceCache").classList.remove("hidden");
  await loadPlaceCacheList();
}

if ($("btnOpenPlaceCache")) {
  $("btnOpenPlaceCache").addEventListener("click", () => openPlaceCacheModal(""));
}
if ($("btnPersonPlaceCache")) {
  $("btnPersonPlaceCache").addEventListener("click", () => {
    const bp = (state.currentPersonDetail && state.currentPersonDetail.person && state.currentPersonDetail.person.birth_place) || "";
    openPlaceCacheModal(bp);
  });
}
if ($("btnResetPlaceForm")) {
  $("btnResetPlaceForm").addEventListener("click", () => resetPlaceCacheForm(""));
}
if ($("placeCacheForm")) {
  $("placeCacheForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const editId = $("pcEditId").value.trim();
    const payload = {
      place_label: $("pcLabel").value.trim(),
      parish: $("pcParish").value.trim(),
      uezd_region: $("pcRegion").value.trim(),
      archive_name: $("pcArchive").value.trim(),
      fund_hint: $("pcFund").value.trim(),
      archive_email: $("pcEmail").value.trim(),
      archive_url: $("pcUrl").value.trim(),
      notes: $("pcNotes").value.trim(),
    };
    if (editId) {
      await api(`/api/place-cache/${encodeURIComponent(editId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      await api("/api/place-cache", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    resetPlaceCacheForm("");
    await loadPlaceCacheList();
    if (state.activePersonXref) await selectPerson(state.activePersonXref);
  });
}


/* ---------------- v0.8.2: GEDCOM Media Import & Document OCR ---------------- */

window.importGedcomMedia = async function (mediaIndex, andRunOcr = false) {
  if (!state.activeTreeId || !state.activePersonXref || !state.currentPersonDetail) return;
  const mediaList = (state.currentPersonDetail.person && state.currentPersonDetail.person.media) || [];
  const item = mediaList[mediaIndex];
  if (!item || !item.file) return;
  try {
    const res = await api(
      `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/import-gedcom-media`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          media_source: item.file,
          title: item.title || "",
          artifact_type: item.is_primary === "1" ? "photo" : "document",
        }),
      }
    );
    await selectPerson(state.activePersonXref);
    await loadPersons();
    if (andRunOcr && res.artifact && res.artifact.id) {
      await runArtifactOcr(res.artifact.id);
    }
  } catch (err) {
    alert(`${t("gedImportErr")}${err.message || err}`);
  }
};

window.runArtifactOcr = async function (artifactId) {
  if (!state.activeTreeId || !state.activePersonXref) return;
  if (!(await ensureCliReady())) return;
  try {
    const data = await api(
      `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/artifacts/${encodeURIComponent(artifactId)}/ocr`,
      { method: "POST" }
    );
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "agent"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-agent"));
    startPolling(data.run.id);
  } catch (err) {
    alert(`${t("ocrStartErr")}${err.message || err}`);
  }
};


/* ---------------- v0.9.0: Side-by-Side Photo + Original-Language OCR Modal ---------------- */

window.openOcrViewer = function (artifactId) {
  if (!state.currentPersonDetail || !state.activeTreeId || !state.activePersonXref) return;
  const art = (state.currentPersonDetail.artifacts || []).find((a) => a.id === artifactId);
  if (!art) return;
  state.ocrArtifactId = artifactId;

  $("ocrViewerTitle").textContent = art.title || t("modalOcrTitle");
  $("ocrViewerText").value = art.ocr_text || "";
  $("ocrViewerSavedMsg").classList.add("hidden");

  const imgEl = $("ocrViewerImg");
  const pdfEl = $("ocrViewerPdf");
  const noImgEl = $("ocrViewerNoImg");
  const zoomBtn = $("btnOcrZoom");

  imgEl.classList.remove("zoomed");
  const rel = art.file_rel_path || "";
  const fileUrl = rel
    ? `/api/trees/${state.activeTreeId}/persons/${encodeURIComponent(state.activePersonXref)}/files/${rel}`
    : "";
  const isImg = /\.(png|jpe?g|webp|gif|bmp)$/i.test(rel);
  const isPdf = /\.pdf$/i.test(rel);

  if (isImg && fileUrl) {
    imgEl.src = fileUrl + (fileUrl.includes("?") ? "&" : "?") + "_t=" + Date.now();
    imgEl.classList.remove("hidden");
    pdfEl.classList.add("hidden");
    pdfEl.src = "about:blank";
    noImgEl.classList.add("hidden");
    if (zoomBtn) zoomBtn.classList.remove("hidden");
  } else if (isPdf && fileUrl) {
    imgEl.classList.add("hidden");
    imgEl.src = "";
    pdfEl.src = fileUrl;
    pdfEl.classList.remove("hidden");
    noImgEl.classList.add("hidden");
    if (zoomBtn) zoomBtn.classList.add("hidden");
  } else {
    imgEl.classList.add("hidden");
    imgEl.src = "";
    pdfEl.classList.add("hidden");
    pdfEl.src = "about:blank";
    noImgEl.classList.remove("hidden");
    if (zoomBtn) zoomBtn.classList.add("hidden");
  }

  $("modalOcrViewer").classList.remove("hidden");
};

if ($("ocrViewerImg")) {
  $("ocrViewerImg").addEventListener("click", () => {
    $("ocrViewerImg").classList.toggle("zoomed");
  });
}
if ($("btnOcrZoom")) {
  $("btnOcrZoom").addEventListener("click", () => {
    $("ocrViewerImg").classList.toggle("zoomed");
  });
}
if ($("btnOcrViewerSave")) {
  $("btnOcrViewerSave").addEventListener("click", async () => {
    if (!state.activeTreeId || !state.ocrArtifactId) return;
    const btn = $("btnOcrViewerSave");
    btn.disabled = true;
    try {
      const text = $("ocrViewerText").value;
      await api(`/api/trees/${state.activeTreeId}/artifacts/${encodeURIComponent(state.ocrArtifactId)}/ocr`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ocr_text: text }),
      });
      $("ocrViewerSavedMsg").classList.remove("hidden");
      if (state.activePersonXref) {
        await selectPerson(state.activePersonXref);
      }
    } catch (err) {
      alert(`${t("ocrSaveErr")}${err.message || err}`);
    } finally {
      btn.disabled = false;
    }
  });
}
if ($("btnOcrViewerRerun")) {
  $("btnOcrViewerRerun").addEventListener("click", async () => {
    const aid = state.ocrArtifactId;
    if (!aid) return;
    closeModals();
    await runArtifactOcr(aid);
  });
}

/* ---------------- App Initialization (Load Language First) ---------------- */

async function initApp() {
  try {
    const data = await api("/api/config");
    state.config = data.config || {};
    state.presets = data.presets || {};
    state.appVersion = data.app_version || "";
    state.releaseNotes = data.release_notes || {};
    state.lang = ["uk", "en", "pl"].includes(state.config.language) ? state.config.language : "uk";
  } catch (_) {
    state.lang = "uk";
  }
  applyI18n();
  await Promise.all([loadTrees(), loadStandalonePersons()]);
  maybeShowWhatsNewOnStartup();
  checkAppUpdateOnStartup();
}

let _pendingAppUpdate = null;

function openUpdateModal(info) {
  _pendingAppUpdate = info;
  const bodyEl = $("updateAvailableBody");
  const btnEl = $("btnDownloadUpdate");
  const laterEl = $("btnUpdateLater");
  const progWrap = $("updateProgressWrap");
  const progBar = $("updateProgressBar");
  const progText = $("updateProgressText");
  const modalEl = $("modalUpdateAvailable");
  if (!bodyEl || !btnEl || !modalEl) return;
  bodyEl.textContent = t("modalUpdateBody")
    .replace("{latest}", `v${info.latest_version}`)
    .replace("{current}", `v${info.current_version}`);
  if (progWrap) progWrap.classList.add("hidden");
  if (progBar) progBar.style.width = "0%";
  if (progText) progText.textContent = "";
  btnEl.disabled = false;
  btnEl.textContent = t("btnDownloadUpdate");
  if (laterEl) laterEl.disabled = false;
  modalEl.classList.remove("hidden");
}

async function runSilentAppUpdate() {
  if (!_pendingAppUpdate) return;
  const btnEl = $("btnDownloadUpdate");
  const laterEl = $("btnUpdateLater");
  const progWrap = $("updateProgressWrap");
  const progBar = $("updateProgressBar");
  const progText = $("updateProgressText");
  const releaseUrl = _pendingAppUpdate.release_url || "https://github.com/ShchypanovK/RootTrace/releases/latest";

  if (btnEl) btnEl.disabled = true;
  if (laterEl) laterEl.disabled = true;
  if (progWrap) progWrap.classList.remove("hidden");
  if (progBar) progBar.style.width = "2%";
  if (progText) progText.textContent = t("updateDownloading").replace("{pct}", "0");

  try {
    await api("/api/updates/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        installer_url: _pendingAppUpdate.installer_url || "",
        version: _pendingAppUpdate.latest_version || "",
      }),
    });

    const timer = setInterval(async () => {
      try {
        const st = await api("/api/updates/status");
        const pct = Number(st.progress || 0);
        if (progBar) progBar.style.width = `${Math.min(100, Math.max(2, pct))}%`;
        if (st.status === "downloading") {
          if (progText) progText.textContent = t("updateDownloading").replace("{pct}", String(pct));
        } else if (st.status === "launching") {
          clearInterval(timer);
          if (progBar) progBar.style.width = "100%";
          if (progText) progText.textContent = t("updateLaunching");
        } else if (st.status === "done") {
          clearInterval(timer);
          if (progBar) progBar.style.width = "100%";
          if (progText) progText.textContent = t("updateDoneFallback");
          if (laterEl) laterEl.disabled = false;
        } else if (st.status === "error") {
          clearInterval(timer);
          if (progText) {
            progText.innerHTML = `${esc(t("updateErrorPrefix"))} ${esc(st.error || "")} · <a href="${esc(releaseUrl)}" target="_blank" rel="noopener" style="color:var(--accent);">${esc(t("updateOpenManual"))}</a>`;
          }
          if (btnEl) btnEl.disabled = false;
          if (laterEl) laterEl.disabled = false;
        }
      } catch (_) {
        clearInterval(timer);
      }
    }, 400);
  } catch (err) {
    if (progText) {
      progText.innerHTML = `${esc(t("updateErrorPrefix"))} ${esc((err && err.message) || String(err))} · <a href="${esc(releaseUrl)}" target="_blank" rel="noopener" style="color:var(--accent);">${esc(t("updateOpenManual"))}</a>`;
    }
    if (btnEl) btnEl.disabled = false;
    if (laterEl) laterEl.disabled = false;
  }
}

if ($("btnDownloadUpdate")) {
  $("btnDownloadUpdate").addEventListener("click", runSilentAppUpdate);
}

function syncDisplayedVersion(ver) {
  if (!ver) return;
  const vTag = `v${String(ver).replace(/^v/i, "")}`;
  const el = document.querySelector(".brand .version");
  if (el) el.textContent = `${vTag} · Multi-GEDCOM + Live CLI`;
  if (document.title) {
    document.title = document.title.replace(/v\d+\.\d+\.\d+/i, vTag);
  }
}

async function checkAppUpdateOnStartup() {
  try {
    const res = await api("/api/updates/app");
    if (res && res.current_version) syncDisplayedVersion(res.current_version);
    if (!res || !res.ok || !res.update_available || !res.latest_version) return;
    openUpdateModal(res);
  } catch (_) {
    // Offline or GitHub rate-limited — stay completely silent
  }
}


/* ---------------- What's New Modal (post-update changelog) ---------------- */

function _parseSemverArr(v) {
  return String(v || "").replace(/^v/i, "").split(".").map((n) => parseInt(n, 10) || 0);
}
function _cmpSemverDesc(a, b) {
  const pa = _parseSemverArr(a);
  const pb = _parseSemverArr(b);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const diff = (pb[i] || 0) - (pa[i] || 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

let _whatsNewWasAutoOpened = false;

async function markWhatsNewVersionSeen() {
  const ver = state.appVersion || "";
  if (!ver) return;
  if (state.config && state.config.last_seen_version === ver) return;
  if (!state.config) state.config = {};
  state.config.last_seen_version = ver;
  try {
    await api("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ last_seen_version: ver }),
    });
  } catch (_) {}
}

function openWhatsNewModal(isAuto = false) {
  const modal = $("modalWhatsNew");
  const badge = $("whatsNewVersionBadge");
  const sub = $("whatsNewSubtitle");
  const listEl = $("whatsNewList");
  const histWrap = $("whatsNewHistoryWrap");
  const histBody = $("whatsNewHistoryBody");
  if (!modal || !listEl) return;

  _whatsNewWasAutoOpened = Boolean(isAuto);
  const ver = state.appVersion || "1.1.4";
  const lang = ["uk", "en", "pl"].includes(state.lang) ? state.lang : "uk";
  const notesMap = state.releaseNotes || {};
  const allVersions = Object.keys(notesMap).sort(_cmpSemverDesc);
  const currentEntry = notesMap[ver] || (allVersions.length ? notesMap[allVersions[0]] : null);

  if (badge) badge.textContent = `v${ver.replace(/^v/i, "")}`;
  if (sub) {
    sub.textContent = isAuto ? t("whatsNewSubtitle") : t("whatsNewManualSubtitle");
  }

  const items = (currentEntry && (currentEntry[lang] || currentEntry.uk || currentEntry.en)) || [];
  if (items.length) {
    listEl.innerHTML = items.map((line) => `<li>${esc(line)}</li>`).join("");
  } else {
    listEl.innerHTML = `<li>${esc(t("whatsNewEmpty"))}</li>`;
  }

  const prevVersions = allVersions.filter((v) => v !== ver);
  if (histWrap && histBody && prevVersions.length) {
    histBody.innerHTML = prevVersions.map((pv) => {
      const entry = notesMap[pv] || {};
      const pvItems = entry[lang] || entry.uk || entry.en || [];
      const dt = entry.date ? ` <span class="muted">(${esc(entry.date)})</span>` : "";
      return `<div><div class="whats-new-prev-ver">v${esc(pv)}${dt}</div><ul class="whats-new-prev-ul">${pvItems.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
    }).join("");
    histWrap.classList.remove("hidden");
    histWrap.open = false;
  } else if (histWrap) {
    histWrap.classList.add("hidden");
  }

  modal.classList.remove("hidden");
}

function closeWhatsNewModal() {
  const modal = $("modalWhatsNew");
  if (modal) modal.classList.add("hidden");
  markWhatsNewVersionSeen();
}

function maybeShowWhatsNewOnStartup() {
  const ver = state.appVersion || "";
  if (!ver) return;
  const seen = (state.config && state.config.last_seen_version) || "";
  if (seen !== ver) {
    openWhatsNewModal(true);
    markWhatsNewVersionSeen();
  }
}

if ($("btnWhatsNewOk")) {
  $("btnWhatsNewOk").addEventListener("click", closeWhatsNewModal);
}
if ($("btnWhatsNewCloseX")) {
  $("btnWhatsNewCloseX").addEventListener("click", closeWhatsNewModal);
}
if ($("btnOpenWhatsNew")) {
  $("btnOpenWhatsNew").addEventListener("click", () => {
    closeModals();
    openWhatsNewModal(false);
  });
}
if ($("brandVersionBadge")) {
  $("brandVersionBadge").addEventListener("click", () => openWhatsNewModal(false));
}

initApp();


/* ---------------- v1.0.0: Two-channel GitHub update checker ---------------- */
if ($("btnCheckUpdates")) {
  $("btnCheckUpdates").addEventListener("click", async () => {
    const box = $("updatesStatusBox");
    const btn = $("btnCheckUpdates");
    if (!box) return;
    btn.disabled = true;
    box.textContent = t("updatesChecking");
    try {
      const res = await api("/api/updates/check");
      const parts = [];
      if (res.app && res.app.ok) {
        if (res.app.update_available) {
          _pendingAppUpdate = res.app;
          parts.push(`<div>${esc(t("updatesAvailable"))} <strong>v${esc(res.app.latest_version)}</strong> · <button type="button" id="btnSettingsInstallUpdate" class="btn btn-primary btn-xs" style="margin-left:6px;">${esc(t("btnDownloadUpdate"))}</button></div>`);
        } else {
          parts.push(`<div>${esc(t("updatesUpToDate"))} (v${esc(res.app.current_version)})</div>`);
        }
      } else if (res.app && res.app.error) {
        parts.push(`<div>RootTrace: ${esc(res.app.error)}</div>`);
      }
      if (res.skill && res.skill.ok) {
        parts.push(`<div style="margin-top:4px;">${esc(t("updatesSkillLatest"))} <a href="${esc(res.skill.repo_url)}" target="_blank" rel="noopener" style="color:var(--accent);"><code>${esc(res.skill.sha)}</code> (${esc(res.skill.date)})</a></div>`);
      }
      box.innerHTML = parts.join("") || "—";
      const sBtn = $("btnSettingsInstallUpdate");
      if (sBtn) {
        sBtn.addEventListener("click", () => {
          openUpdateModal(res.app);
          runSilentAppUpdate();
        });
      }
    } catch (err) {
      box.textContent = "⚠️ " + (err && err.message ? err.message : String(err));
    } finally {
      btn.disabled = false;
    }
  });
}


/* Instant floating hover tooltip for [data-tooltip] elements (never clipped by overflow scroll) */
(function initInstantTooltips() {
  let tipEl = null;
  function ensureTip() {
    if (!tipEl) {
      tipEl = document.createElement("div");
      tipEl.id = "rtHoverTooltip";
      tipEl.className = "rt-hover-tooltip hidden";
      document.body.appendChild(tipEl);
    }
    return tipEl;
  }
  function positionTip(target) {
    const el = ensureTip();
    const rect = target.getBoundingClientRect();
    el.classList.remove("hidden");
    const tipRect = el.getBoundingClientRect();
    let top = rect.top - tipRect.height - 8;
    if (top < 8) top = rect.bottom + 8;
    let left = rect.left + (rect.width - tipRect.width) / 2;
    if (left < 8) left = 8;
    if (left + tipRect.width > window.innerWidth - 8) {
      left = Math.max(8, window.innerWidth - tipRect.width - 8);
    }
    el.style.top = `${Math.round(top)}px`;
    el.style.left = `${Math.round(left)}px`;
  }
  document.addEventListener("mouseover", (ev) => {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-tooltip]") : null;
    if (!target) return;
    const text = target.getAttribute("data-tooltip");
    if (!text) return;
    const el = ensureTip();
    el.textContent = text;
    positionTip(target);
  });
  document.addEventListener("mouseout", (ev) => {
    const target = ev.target && ev.target.closest ? ev.target.closest("[data-tooltip]") : null;
    if (!target || !tipEl) return;
    if (ev.relatedTarget && target.contains(ev.relatedTarget)) return;
    tipEl.classList.add("hidden");
  });
  window.addEventListener("scroll", () => { if (tipEl) tipEl.classList.add("hidden"); }, true);
})();


/* ---------------- v1.0.9: Batch Search Queue ---------------- */

function isInBatchQueue(treeId, xref) {
  return (state.batchQueue || []).some((it) => it.tree_id === treeId && it.xref === xref);
}

function syncQueueCurrentButton() {
  const btn = $("btnQueueCurrent");
  if (!btn || !state.activeTreeId || !state.activePersonXref) return;
  const inQ = isInBatchQueue(state.activeTreeId, state.activePersonXref);
  btn.textContent = inQ ? t("btnQueueCurrentIn") : t("btnQueueCurrent");
  btn.classList.toggle("btn-accent-outline", inQ);
  btn.classList.toggle("btn-secondary", !inQ);
}

function toggleBatchQueueItem(treeId, xref, fullName) {
  if (state.batchQueueRunning) return;
  const idx = state.batchQueue.findIndex((it) => it.tree_id === treeId && it.xref === xref);
  if (idx >= 0) {
    state.batchQueue.splice(idx, 1);
  } else {
    state.batchQueue.push({ tree_id: treeId, xref, full_name: fullName || xref, status: "pending", run_id: "", error: "" });
  }
  renderBatchQueueBar();
  syncQueueCurrentButton();
  document.querySelectorAll(".person-row").forEach((row) => {
    const rx = row.getAttribute("data-xref");
    const b = row.querySelector(".bq-row-btn");
    if (!b || !rx) return;
    const inQ = isInBatchQueue(state.activeTreeId, rx);
    b.classList.toggle("in-queue", inQ);
    b.textContent = inQ ? "✓" : "＋";
    b.title = inQ ? t("bqToggleRem") : t("bqToggleAdd");
  });
}
window.toggleBatchQueueItem = toggleBatchQueueItem;

function renderBatchQueueBar() {
  const bar = $("batchQueueBar");
  const titleEl = $("bqTitle");
  const itemsEl = $("bqItems");
  const btnStart = $("btnStartQueue");
  const btnStop = $("btnStopQueue");
  const btnClear = $("btnClearQueue");
  if (!bar || !itemsEl) return;

  const items = state.batchQueue || [];
  if (!items.length && !state.batchQueueRunning) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");

  if (state.batchQueueRunning) {
    const done = items.filter((x) => x.status === "completed" || x.status === "failed" || x.status === "stopped").length;
    titleEl.textContent = `${t("bqRunningPrefix")}${done}/${items.length}`;
  } else {
    titleEl.textContent = `${t("bqTitlePrefix")}${items.length}`;
  }

  btnStart.classList.toggle("hidden", state.batchQueueRunning || !items.length);
  btnStop.classList.toggle("hidden", !state.batchQueueRunning);
  btnClear.disabled = state.batchQueueRunning;

  const iconMap = { pending: "⏳", running: "▶", completed: "✓", failed: "✕", stopped: "■" };
  itemsEl.innerHTML = items
    .map((it) => {
      const st = it.status || "pending";
      const icon = iconMap[st] || "⏳";
      const rmBtn = !state.batchQueueRunning
        ? `<span class="bq-rm" onclick="event.stopPropagation(); toggleBatchQueueItem('${esc(it.tree_id)}', '${esc(it.xref)}', '${esc(it.full_name)}')">×</span>`
        : "";
      return `<div class="bq-chip bq-st-${esc(st)}" onclick="openQueuedPerson('${esc(it.tree_id)}', '${esc(it.xref)}')"><span>${icon} ${esc(it.full_name)}</span>${rmBtn}</div>`;
    })
    .join("");
}

async function openQueuedPerson(treeId, xref) {
  if (treeId && treeId !== state.activeTreeId) {
    state.activeTreeId = treeId;
    await loadPersons();
  }
  if (xref) selectPerson(xref);
}
window.openQueuedPerson = openQueuedPerson;

async function pollBatchQueueStatus() {
  try {
    const q = await api("/api/batch-queue");
    const wasRunning = state.batchQueueRunning;
    state.batchQueueRunning = Boolean(q.running);
    if (q.items && q.items.length) {
      state.batchQueue = q.items;
    }
    renderBatchQueueBar();
    syncQueueCurrentButton();
    if (!q.running && state.batchPollTimer) {
      clearInterval(state.batchPollTimer);
      state.batchPollTimer = null;
      if (wasRunning) {
        await loadPersons();
        if (state.activePersonXref) {
          await refreshCurrentPersonData();
        }
      }
    }
  } catch (_) {}
}

if ($("btnQueueCurrent")) {
  $("btnQueueCurrent").addEventListener("click", () => {
    if (!state.activeTreeId || !state.activePersonXref) return;
    toggleBatchQueueItem(state.activeTreeId, state.activePersonXref, state.activePersonName || state.activePersonXref);
  });
}

if ($("btnStartQueue")) {
  $("btnStartQueue").addEventListener("click", async () => {
    if (!state.batchQueue.length || state.batchQueueRunning) return;
    try {
      const scopeMode = $("agentScopeMode") ? $("agentScopeMode").value : "person";
      const goal = $("agentGoal") ? $("agentGoal").value.trim() : "";
      const q = await api("/api/batch-queue/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: state.batchQueue.map((it) => ({ tree_id: it.tree_id, xref: it.xref, full_name: it.full_name })),
          scope_mode: scopeMode,
          research_goal: goal,
        }),
      });
      state.batchQueueRunning = Boolean(q.running);
      state.batchQueue = q.items || state.batchQueue;
      renderBatchQueueBar();
      if (!state.batchPollTimer) {
        state.batchPollTimer = setInterval(pollBatchQueueStatus, 3000);
      }
    } catch (err) {
      alert(err.message || String(err));
    }
  });
}

if ($("btnStopQueue")) {
  $("btnStopQueue").addEventListener("click", async () => {
    try {
      await api("/api/batch-queue/stop", { method: "POST" });
      await pollBatchQueueStatus();
    } catch (_) {}
  });
}

if ($("btnClearQueue")) {
  $("btnClearQueue").addEventListener("click", () => {
    if (state.batchQueueRunning) return;
    state.batchQueue = [];
    renderBatchQueueBar();
    syncQueueCurrentButton();
    document.querySelectorAll(".bq-row-btn").forEach((b) => {
      b.classList.remove("in-queue");
      b.textContent = "＋";
      b.title = t("bqToggleAdd");
    });
  });
}

pollBatchQueueStatus().then(() => {
  if (state.batchQueueRunning && !state.batchPollTimer) {
    state.batchPollTimer = setInterval(pollBatchQueueStatus, 3000);
  }
});


/* ---------------- v1.1.0: Standalone Relatives Linking ---------------- */

function renderExistingStandaloneLinks() {
  const box = $("existingLinksList");
  if (!box) return;
  const links = (state.currentPersonDetail && state.currentPersonDetail.standalone_links) || [];
  if (!links.length) {
    box.innerHTML = `<div class="muted" style="font-size:12.5px;">${esc(t("noLinksYet"))}</div>`;
    return;
  }
  const roleMap = {
    father: t("relTypeFather"),
    mother: t("relTypeMother"),
    spouse: t("relTypeSpouse"),
    child: t("relTypeChild"),
    sibling: t("relTypeSibling"),
  };
  box.innerHTML = links
    .map(
      (lk) => `
      <div class="link-rel-row">
        <span><strong>${esc(lk.full_name)}</strong> <span class="muted">(${esc(roleMap[lk.relation_type] || lk.relation_type)}${lk.birth_year ? ", " + esc(lk.birth_year) : ""})</span></span>
        <button type="button" class="btn btn-secondary btn-xs" onclick="unlinkStandaloneRelative('${esc(lk.related_xref)}')">× ${esc(t("btnUnlink"))}</button>
      </div>`
    )
    .join("");
}

async function openLinkRelativeModal() {
  if (!state.activePersonXref) return;
  try {
    const res = await api("/api/standalone/persons");
    const others = (res.items || []).filter((p) => p.xref !== state.activePersonXref);
    const sel = $("linkRelativeTarget");
    const saveBtn = $("btnSaveRelativeLink");
    if (!others.length) {
      sel.innerHTML = `<option value="">${esc(t("noOtherStandalone"))}</option>`;
      saveBtn.disabled = true;
    } else {
      sel.innerHTML = others
        .map((p) => `<option value="${esc(p.xref)}">${esc(p.full_name)}${p.birth_year ? " (" + esc(p.birth_year) + ")" : ""}</option>`)
        .join("");
      saveBtn.disabled = false;
    }
    renderExistingStandaloneLinks();
    openModal("modalLinkRelative");
  } catch (err) {
    alert(err.message || String(err));
  }
}

async function unlinkStandaloneRelative(relatedXref) {
  if (!state.activePersonXref || !relatedXref) return;
  try {
    const updated = await api(
      `/api/standalone/persons/${encodeURIComponent(state.activePersonXref)}/links/${encodeURIComponent(relatedXref)}`,
      { method: "DELETE" }
    );
    renderPersonWorkspace(updated, { keepTerminal: true });
    renderExistingStandaloneLinks();
  } catch (err) {
    alert(err.message || String(err));
  }
}
window.unlinkStandaloneRelative = unlinkStandaloneRelative;

if ($("btnLinkRelative")) {
  $("btnLinkRelative").addEventListener("click", openLinkRelativeModal);
}

if ($("btnSaveRelativeLink")) {
  $("btnSaveRelativeLink").addEventListener("click", async () => {
    const relatedXref = $("linkRelativeTarget") ? $("linkRelativeTarget").value : "";
    const relationType = $("linkRelativeType") ? $("linkRelativeType").value : "spouse";
    if (!relatedXref || !state.activePersonXref) return;
    try {
      const updated = await api(`/api/standalone/persons/${encodeURIComponent(state.activePersonXref)}/links`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ related_xref: relatedXref, relation_type: relationType }),
      });
      renderPersonWorkspace(updated, { keepTerminal: true });
      renderExistingStandaloneLinks();
    } catch (err) {
      alert(err.message || String(err));
    }
  });
}


/* ---------------- v1.1.3: Send Report / Highlighted Text to AI (CLI & Web) ---------------- */

function getActiveAiInfo() {
  const preset = (state.config && state.config.cli_preset) || "agy";
  const cmd = ((state.config && state.config.cli_command_template) || "").toLowerCase();
  if (preset.includes("claude") || cmd.includes("claude")) {
    return { key: "claude", name: "Claude", webUrl: "https://claude.ai/new" };
  }
  if (preset.includes("codex") || cmd.includes("codex") || preset.includes("chatgpt")) {
    return { key: "chatgpt", name: "ChatGPT / Codex", webUrl: "https://chatgpt.com/" };
  }
  return { key: "gemini", name: "Gemini", webUrl: "https://gemini.google.com/app" };
}

function updateAiMenuLabels() {
  const ai = getActiveAiInfo();
  const cliBtn = $("btnAiSendCli");
  if (cliBtn) {
    cliBtn.textContent = t("aiMenuCli", { ai: ai.name });
  }
}

function _buildPersonContextHeader() {
  const p = state.currentPersonDetail && state.currentPersonDetail.person;
  if (!p) return state.activePersonName ? `Person: ${state.activePersonName}` : "";
  const bits = [p.full_name || state.activePersonName];
  if (p.birth_date || p.birth_place) bits.push(`${t("lblBirth")}: ${p.birth_date || "?"} (${p.birth_place || "?"})`);
  if (p.death_date || p.death_place) bits.push(`${t("lblDeath")}: ${p.death_date || "?"} (${p.death_place || "?"})`);
  return bits.join(" | ");
}

async function sendReportToAi(target, selectedText = "", selectedHref = "") {
  const menu = $("aiDropdownMenu");
  if (menu) menu.classList.add("hidden");
  const pop = document.getElementById("rtTextSelPopover");
  if (pop) pop.classList.add("hidden");

  const aiActive = getActiveAiInfo();
  const sel = (selectedText || "").trim();
  const href = (selectedHref || "").trim();

  if (target === "cli") {
    closeInAppViewer();
    // Switch to CLI Search tab
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "agent"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-agent"));
    const goalInp = $("agentGoal");
    if (goalInp) {
      if (sel) {
        const snippet = sel.length > 420 ? sel.slice(0, 420) + "…" : sel;
        goalInp.value = `${t("aiCliFollowupPrefix")}«${snippet}»${href ? " (" + href + ")" : ""}`;
      } else {
        goalInp.value = t("aiCliFullFollowup");
      }
      goalInp.focus();
      goalInp.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    return;
  }

  const webTargets = {
    gemini: { name: "Gemini", url: "https://gemini.google.com/app", supportsQuery: false },
    chatgpt: { name: "ChatGPT", url: "https://chatgpt.com/", supportsQuery: true },
    claude: { name: "Claude", url: "https://claude.ai/new", supportsQuery: true },
  };
  const chosen = webTargets[target] || webTargets[aiActive.key] || webTargets.gemini;
  const ctxLine = _buildPersonContextHeader();
  let promptText = "";

  if (sel) {
    promptText =
      `${t("aiPromptLeadSel")}${ctxLine ? " (" + ctxLine + ")" : ""}:\n\n` +
      `«${sel}»${href ? "\nURL: " + href : ""}`;
  } else {
    const payload = getViewerSharePayload(40000);
    const reportBody = (payload.bodyText || "").slice(0, 40000);
    promptText =
      `${t("aiPromptLeadFull")}\n` +
      `${ctxLine ? ctxLine + "\n" : ""}` +
      `${payload.title}\n\n${reportBody}`.trim();
  }

  try {
    await navigator.clipboard.writeText(promptText);
  } catch (_) {
    try {
      const ta = document.createElement("textarea");
      ta.value = promptText;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    } catch (_) {}
  }

  let openUrl = chosen.url;
  if (sel && chosen.supportsQuery && promptText.length <= 1400) {
    openUrl = `${chosen.url}?q=${encodeURIComponent(promptText)}`;
  }
  window.open(openUrl, "_blank", "noopener");

  const toast = $("shareToastBar");
  if (toast) {
    toast.textContent = t("toastAiCopied", { ai: chosen.name });
    toast.classList.remove("hidden");
  }
}
window.sendReportToAi = sendReportToAi;

if ($("btnAskAiMenu")) {
  $("btnAskAiMenu").addEventListener("click", (e) => {
    e.stopPropagation();
    updateAiMenuLabels();
    const menu = $("aiDropdownMenu");
    if (menu) menu.classList.toggle("hidden");
  });
}
document.addEventListener("click", (e) => {
  const wrap = $("aiDropdownWrap");
  const menu = $("aiDropdownMenu");
  if (menu && !menu.classList.contains("hidden") && wrap && !wrap.contains(e.target)) {
    menu.classList.add("hidden");
  }
});

function _getOrCreateSelPopover() {
  let pop = document.getElementById("rtTextSelPopover");
  if (!pop) {
    pop = document.createElement("div");
    pop.id = "rtTextSelPopover";
    pop.className = "text-sel-popover hidden";
    document.body.appendChild(pop);
  }
  return pop;
}

function _showSelectionPopover(selText, selHref, clientX, clientY) {
  const pop = _getOrCreateSelPopover();
  const ai = getActiveAiInfo();
  pop.innerHTML = "";

  const btnCli = document.createElement("button");
  btnCli.type = "button";
  btnCli.className = "sel-primary";
  btnCli.textContent = t("aiSelAskCli", { ai: ai.name });
  btnCli.onmousedown = (ev) => ev.preventDefault();
  btnCli.onclick = () => sendReportToAi("cli", selText, selHref);

  const btnWeb = document.createElement("button");
  btnWeb.type = "button";
  btnWeb.textContent = t("aiSelOpenWeb", { ai: ai.name });
  btnWeb.onmousedown = (ev) => ev.preventDefault();
  btnWeb.onclick = () => sendReportToAi(ai.key, selText, selHref);

  const btnCopy = document.createElement("button");
  btnCopy.type = "button";
  btnCopy.textContent = t("aiSelCopy");
  btnCopy.onmousedown = (ev) => ev.preventDefault();
  btnCopy.onclick = async () => {
    try { await navigator.clipboard.writeText(selHref ? `${selText} (${selHref})` : selText); } catch (_) {}
    pop.classList.add("hidden");
  };

  pop.appendChild(btnCli);
  pop.appendChild(btnWeb);
  pop.appendChild(btnCopy);
  pop.classList.remove("hidden");

  const pw = pop.offsetWidth || 300;
  const ph = pop.offsetHeight || 36;
  const left = Math.max(12, Math.min(window.innerWidth - pw - 12, clientX - pw / 2));
  const top = Math.max(12, clientY - ph - 10);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

function attachReportSelectionToolbar(doc, frameEl) {
  if (!doc || !doc.body) return;
  const hide = () => {
    const pop = document.getElementById("rtTextSelPopover");
    if (pop) pop.classList.add("hidden");
  };
  doc.addEventListener("mouseup", () => {
    setTimeout(() => {
      const sel = doc.getSelection ? doc.getSelection() : null;
      const txt = sel ? sel.toString().trim() : "";
      if (!txt || txt.length < 2) {
        hide();
        return;
      }
      let href = "";
      try {
        const anchorNode = sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
        const link = anchorNode && anchorNode.closest ? anchorNode.closest("a[href]") : null;
        if (link) href = link.getAttribute("href") || "";
      } catch (_) {}
      try {
        const range = sel.getRangeAt(0);
        const rect = range.getBoundingClientRect();
        const fRect = frameEl.getBoundingClientRect();
        _showSelectionPopover(txt, href, fRect.left + rect.left + rect.width / 2, fRect.top + rect.top);
      } catch (_) {}
    }, 10);
  });
  doc.addEventListener("mousedown", () => hide());
}

if ($("reportViewerText")) {
  $("reportViewerText").addEventListener("mouseup", () => {
    setTimeout(() => {
      const sel = window.getSelection();
      const txt = sel ? sel.toString().trim() : "";
      const pop = document.getElementById("rtTextSelPopover");
      if (!txt || txt.length < 2) {
        if (pop) pop.classList.add("hidden");
        return;
      }
      try {
        const rect = sel.getRangeAt(0).getBoundingClientRect();
        _showSelectionPopover(txt, "", rect.left + rect.width / 2, rect.top);
      } catch (_) {}
    }, 10);
  });
}
if ($("reportViewer")) {
  $("reportViewer").addEventListener("scroll", () => {
    const pop = document.getElementById("rtTextSelPopover");
    if (pop) pop.classList.add("hidden");
  });
}
