import { getBackendBase } from "./requestContext";

export function createProjectRepoController(deps) {
  const {
    backendUrlEl,
    projectDbSelectEl,
    projectDbStatusEl,
    projectRepoPathEl,
    projectRepoResultsEl,
    intentWorkspaceStatusEl,
    intentEditorEl,
    intentSelectedPathEl,
    fetchJson,
    renderEditorGutter,
  } = deps;

  function selectedProjectId() {
    return (projectDbSelectEl?.value || "").trim();
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function parentPath(path) {
    const clean = String(path || "").trim().replace(/^\/+|\/+$/g, "");
    if (!clean) return "";
    const parts = clean.split("/");
    parts.pop();
    return parts.join("/");
  }

  async function refreshDbProjects() {
    const base = getBackendBase(backendUrlEl);
    if (!base) return;
    try {
      const data = await fetchJson(`${base}/api/projects?limit=50`);
      const projects = data.projects || [];
      projectDbSelectEl.innerHTML = projects.length
        ? projects.map((p) => `<option value="${p.id}">${p.name} (${p.snapshot_count || 0} snapshots)</option>`).join("")
        : `<option value="">No projects found</option>`;
      projectDbStatusEl.textContent = projects.length
        ? `Loaded ${projects.length} projects from DB`
        : "No DB projects yet. Use New Project to create one.";
    } catch (err) {
      projectDbStatusEl.textContent = `Failed to load projects: ${err.message}`;
    }
  }

  async function browseProjectRepoPath(pathOverride = null) {
    const base = getBackendBase(backendUrlEl);
    const projectId = selectedProjectId();
    const path = (pathOverride ?? projectRepoPathEl?.value ?? "").trim();
    if (!base || !projectId) {
      projectRepoResultsEl.innerHTML = "<p>Select a project first.</p>";
      return;
    }
    projectRepoResultsEl.innerHTML = "<p>Loading repository path...</p>";
    try {
      const data = await fetchJson(`${base}/api/projects/${encodeURIComponent(projectId)}/repo/tree?path=${encodeURIComponent(path)}`);
      const items = data.items || [];
      const currentPath = data.path || "";
      if (projectRepoPathEl) projectRepoPathEl.value = currentPath;
      const up = parentPath(currentPath);
      const upButton = currentPath ? `<button type="button" data-pr-dir="${escapeHtml(up)}">Up</button>` : "";
      projectRepoResultsEl.innerHTML =
        `<p><strong>Project ID:</strong> ${escapeHtml(projectId)} <strong>Path:</strong> /${escapeHtml(currentPath)}</p>` +
        upButton +
        (items.length
          ? `<ul>${items
              .map((item) => {
                const itemPath = escapeHtml(item.path || "");
                const label = escapeHtml(item.name || item.path || "(unknown)");
                if (item.type === "dir") return `<li>[DIR] <button type="button" data-pr-dir="${itemPath}">${label}</button></li>`;
                return `<li>[FILE] <button type="button" data-pr-file="${itemPath}">${label}</button></li>`;
              })
              .join("")}</ul>`
          : "<p>This folder is empty.</p>");
      projectRepoResultsEl.querySelectorAll("[data-pr-dir]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const next = btn.getAttribute("data-pr-dir") || "";
          await browseProjectRepoPath(next);
        });
      });
      projectRepoResultsEl.querySelectorAll("[data-pr-file]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const next = btn.getAttribute("data-pr-file") || "";
          if (projectRepoPathEl) projectRepoPathEl.value = next;
          await openProjectRepoFile();
        });
      });
    } catch (err) {
      projectRepoResultsEl.innerHTML = `<p>Failed to browse project repo: ${escapeHtml(err.message)}</p>`;
    }
  }

  async function openProjectRepoFile() {
    const base = getBackendBase(backendUrlEl);
    const projectId = selectedProjectId();
    const path = (projectRepoPathEl?.value || "").trim();
    if (!base || !projectId || !path) return;
    projectRepoResultsEl.innerHTML = "<p>Loading file...</p>";
    try {
      const data = await fetchJson(`${base}/api/projects/${encodeURIComponent(projectId)}/repo/file?path=${encodeURIComponent(path)}`);
      const content = String(data.content || "");
      const preview = content.length > 20000 ? `${content.slice(0, 20000)}\n\n...truncated...` : content;
      projectRepoResultsEl.innerHTML = `<p><strong>${escapeHtml(path)}</strong></p><pre>${escapeHtml(preview)}</pre>`;
      intentEditorEl.value = content;
      renderEditorGutter();
      intentSelectedPathEl.textContent = `project://${projectId}/${path}`;
      intentWorkspaceStatusEl.innerHTML = `<p><strong>Loaded from project repo:</strong> ${escapeHtml(path)}</p>`;
    } catch (err) {
      projectRepoResultsEl.innerHTML = `<p>Failed to open file: ${escapeHtml(err.message)}</p>`;
    }
  }

  async function loadLatestSnapshotForSelectedProject() {
    const base = getBackendBase(backendUrlEl);
    const projectId = selectedProjectId();
    if (!base || !projectId) {
      projectDbStatusEl.textContent = "Select a project first.";
      return { ok: false, reason: "missing_project" };
    }
    try {
      const data = await fetchJson(`${base}/api/projects/${encodeURIComponent(projectId)}/latest`);
      const snap = data.snapshot;
      if (!snap) {
        projectDbStatusEl.textContent = "No snapshot found for selected project.";
        return { ok: false, reason: "missing_snapshot" };
      }
      const harnessState = snap.harness_state || {};
      const modules = harnessState.modules || {};
      const moduleNames = Object.keys(modules);
      projectDbStatusEl.textContent = `Latest snapshot ${snap.id} loaded. Modules: ${moduleNames.length}. Source: ${snap.source}`;
      intentWorkspaceStatusEl.innerHTML = `<p><strong>DB Snapshot:</strong> ${snap.id}</p><p><strong>Module count:</strong> ${moduleNames.length}</p>`;
      intentEditorEl.value = JSON.stringify(
        { snapshotId: snap.id, system: harnessState.system || {}, rules: harnessState.rules || {}, modules: moduleNames },
        null,
        2
      );
      renderEditorGutter();
      intentSelectedPathEl.textContent = "db://latest-project-snapshot";
      if (projectRepoPathEl) projectRepoPathEl.value = "";
      await browseProjectRepoPath("");
      return { ok: true, snapshot_id: snap.id, module_count: moduleNames.length };
    } catch (err) {
      projectDbStatusEl.textContent = `Failed to load latest snapshot: ${err.message}`;
      return { ok: false, reason: "load_failed", error: String(err.message || err) };
    }
  }

  return {
    selectedProjectId,
    refreshDbProjects,
    browseProjectRepoPath,
    openProjectRepoFile,
    loadLatestSnapshotForSelectedProject,
  };
}

