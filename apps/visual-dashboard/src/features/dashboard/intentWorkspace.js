import { getBackendBase } from "./requestContext";

export function createIntentWorkspaceController(deps) {
  const {
    backendUrlEl,
    projectDbSelectEl,
    intentFileSelectEl,
    intentEditorEl,
    intentSelectedPathEl,
    intentWorkspaceStatusEl,
    intentWorkspaceErrorEl,
    intentEditorGutterEl,
    intentFileMetaEl,
    intentFileListEl,
    commitErrorsLogEl,
    fetchJson,
    showError,
    clearError,
  } = deps;

  function renderEditorGutter() {
    const lines = (intentEditorEl.value || "").split("\n").length;
    intentEditorGutterEl.textContent = Array.from({ length: Math.max(1, lines) }, (_, i) => String(i + 1)).join("\n");
  }

  function escapeAttr(value) {
    return String(value || "").replace(/"/g, "&quot;");
  }

  function renderIntentFileList(files, selected) {
    intentFileSelectEl.innerHTML = files.map((f) => `<option value="${escapeAttr(f)}">${f}</option>`).join("");
    intentFileListEl.innerHTML = files
      .map((f) => `<li class="${f === selected ? "active" : ""}" data-file-path="${escapeAttr(f)}">${f}</li>`)
      .join("");
    intentFileListEl.querySelectorAll("li[data-file-path]").forEach((rowEl) => {
      rowEl.addEventListener("click", () => {
        const next = rowEl.getAttribute("data-file-path");
        if (!next) return;
        intentFileSelectEl.value = next;
        intentFileListEl.querySelectorAll("li").forEach((item) => item.classList.remove("active"));
        rowEl.classList.add("active");
        loadSelectedIntentFile();
      });
    });
    if (selected) intentFileSelectEl.value = selected;
  }

  async function loadSelectedIntentFile() {
    clearError(intentWorkspaceErrorEl);
    const base = getBackendBase(backendUrlEl);
    const projectId = (projectDbSelectEl?.value || "").trim();
    const filePath = intentFileSelectEl.value;
    if (!base || !projectId || !filePath) return;
    try {
      const encoded = encodeURIComponent(filePath);
      const result = await fetchJson(`${base}/api/projects/${encodeURIComponent(projectId)}/intents/file?file_path=${encoded}`);
      intentEditorEl.value = result.content || "";
      renderEditorGutter();
      intentSelectedPathEl.textContent = result.file_path || filePath;
      intentWorkspaceStatusEl.innerHTML = `<p><strong>Loaded:</strong> ${result.file_path}</p>`;
    } catch (err) {
      showError(intentWorkspaceErrorEl, `Failed to load file: ${err.message}. For README or draft endpoints, start backend at ${base}.`);
    }
  }

  async function refreshIntentWorkspace() {
    clearError(intentWorkspaceErrorEl);
    const base = getBackendBase(backendUrlEl);
    const projectId = (projectDbSelectEl?.value || "").trim();
    if (!base) {
      showError(intentWorkspaceErrorEl, "Backend URL is required for harness workspace.");
      return;
    }
    if (!projectId) {
      intentFileSelectEl.innerHTML = "";
      intentFileListEl.innerHTML = "";
      intentFileMetaEl.innerHTML = "<p><strong>Select a DB project</strong> in the Projects tab to view intent files.</p>";
      return;
    }
    try {
      const filesResp = await fetchJson(`${base}/api/projects/${encodeURIComponent(projectId)}/intents/files`);
      const files = filesResp?.files || [];
      const current = intentFileSelectEl.value;
      const selected = files.includes(current) ? current : files[0];
      intentFileMetaEl.innerHTML = `
      <p><strong>Total editable files:</strong> ${files.length}</p>
      <p><strong>Source of truth:</strong> DB-backed project intent files</p>
      <p><strong>Project:</strong> ${projectId}</p>
      <p><strong>Endpoints:</strong> /api/projects/{project_id}/intents/*</p>
    `;
      renderIntentFileList(files, selected);
      if (selected) await loadSelectedIntentFile();
    } catch (err) {
      intentFileSelectEl.innerHTML = "";
      intentFileListEl.innerHTML = "";
      intentFileMetaEl.innerHTML = `
      <p><strong>Total editable files:</strong> 0</p>
      <p><strong>Source of truth:</strong> DB-backed project intent files</p>
      <p><strong>Endpoints:</strong> /api/projects/{project_id}/intents/*</p>
    `;
      showError(
        intentWorkspaceErrorEl,
        `Failed to load files from /api/projects/{project_id}/intents/files (${err.message}). Backend project API is required.`
      );
    }
    commitErrorsLogEl.textContent = "Commit errors are tracked in DB-backed project artifacts/events.";
  }

  return {
    renderEditorGutter,
    loadSelectedIntentFile,
    refreshIntentWorkspace,
  };
}

