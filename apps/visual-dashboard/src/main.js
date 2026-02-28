import mermaid from "mermaid";
import "./style.css";
import { fetchJson, postJson } from "./api/client";
import { toDagMermaid, toSystemMermaid } from "./features/architecture/graph";
import {
  renderActivity,
  renderAutonomy,
  renderBuildCoverage,
  renderExecutorLoopReport,
  renderExecutorReport,
  renderHealth,
  renderTaskQueue,
  renderTaskRuns,
  renderTelemetry,
  renderValidationReport,
} from "./features/dashboard/renderers";
import { createIntentWorkspaceController } from "./features/dashboard/intentWorkspace";
import { createProjectRepoController } from "./features/dashboard/projectRepo";
import { setupProjectWizard } from "./features/dashboard/projectWizard";
import { getRequestContext } from "./features/dashboard/requestContext";

mermaid.initialize({ startOnLoad: false, securityLevel: "loose" });

const el = {
  systemGraph: document.getElementById("system-graph"),
  taskDag: document.getElementById("task-dag"),
  health: document.getElementById("health"),
  refreshBtn: document.getElementById("refresh"),
  autoRefreshBtn: document.getElementById("auto-refresh"),
  lastUpdated: document.getElementById("last-updated"),
  validationSummary: document.getElementById("validation-summary"),
  validationComponents: document.getElementById("validation-components"),
  taskRuns: document.getElementById("task-runs"),
  taskQueueSummary: document.getElementById("task-queue-summary"),
  taskQueueNext: document.getElementById("task-queue-next"),
  claimNextBtn: document.getElementById("claim-next"),
  completeRunningBtn: document.getElementById("complete-running"),
  executorRunOnceBtn: document.getElementById("executor-run-once"),
  executorRunLoopBtn: document.getElementById("executor-run-loop"),
  activityCurrent: document.getElementById("activity-current"),
  activityFeed: document.getElementById("activity-feed"),
  telemetry: document.getElementById("telemetry"),
  autonomySummary: document.getElementById("autonomy-summary"),
  autonomyActions: document.getElementById("autonomy-actions"),
  projectCreateName: document.getElementById("project-create-name"),
  projectCreateBtn: document.getElementById("project-create"),
  projectWizardModal: document.getElementById("project-wizard-modal"),
  projectWizardName: document.getElementById("project-wizard-name"),
  projectWizardCreateBtn: document.getElementById("project-wizard-create"),
  projectWizardCancelBtn: document.getElementById("project-wizard-cancel"),
  projectWizardCloseTopBtn: document.getElementById("project-wizard-close-top"),
  projectDbRefreshBtn: document.getElementById("project-db-refresh"),
  projectDbSelect: document.getElementById("project-db-select"),
  projectDbLoadLatestBtn: document.getElementById("project-db-load-latest"),
  projectDbStatus: document.getElementById("project-db-status"),
  projectRepoPath: document.getElementById("project-repo-path"),
  projectRepoBrowseBtn: document.getElementById("project-repo-browse"),
  projectRepoOpenFileBtn: document.getElementById("project-repo-open-file"),
  projectRepoResults: document.getElementById("project-repo-results"),
  runTickBtn: document.getElementById("run-tick"),
  systemError: document.getElementById("system-error"),
  dagError: document.getElementById("dag-error"),
  validationError: document.getElementById("validation-error"),
  taskRunsError: document.getElementById("task-runs-error"),
  taskQueueError: document.getElementById("task-queue-error"),
  executorError: document.getElementById("executor-error"),
  executorReport: document.getElementById("executor-report"),
  executorLoopReport: document.getElementById("executor-loop-report"),
  activityError: document.getElementById("activity-error"),
  telemetryError: document.getElementById("telemetry-error"),
  autonomyError: document.getElementById("autonomy-error"),
  intentFileSelect: document.getElementById("intent-file-select"),
  intentLoadBtn: document.getElementById("intent-load"),
  intentSaveBtn: document.getElementById("intent-save"),
  intentEditor: document.getElementById("intent-editor"),
  intentWorkspaceError: document.getElementById("intent-workspace-error"),
  intentWorkspaceStatus: document.getElementById("intent-workspace-status"),
  commitErrorsLog: document.getElementById("commit-errors-log"),
  intentFileList: document.getElementById("intent-file-list"),
  intentFileMeta: document.getElementById("intent-file-meta"),
  coverageError: document.getElementById("coverage-error"),
  coverageSummary: document.getElementById("coverage-summary"),
  coverageTable: document.getElementById("coverage-table"),
  generateNowBtn: document.getElementById("generate-now"),
  tabProjectsBtn: document.getElementById("tab-projects"),
  tabFilesBtn: document.getElementById("tab-files"),
  tabArchitectureBtn: document.getElementById("tab-architecture"),
  tabLogsBtn: document.getElementById("tab-logs"),
  panelProjects: document.getElementById("panel-projects"),
  panelFiles: document.getElementById("panel-files"),
  panelArchitecture: document.getElementById("panel-architecture"),
  panelLogs: document.getElementById("panel-logs"),
  intentSelectedPath: document.getElementById("intent-selected-path"),
  intentEditorGutter: document.getElementById("intent-editor-gutter"),
};

let autoRefreshTimer = null;
let lastTaskRuns = [];
const dashboardErrorNodes = [
  "systemError",
  "dagError",
  "validationError",
  "taskRunsError",
  "taskQueueError",
  "executorError",
  "activityError",
  "telemetryError",
  "autonomyError",
  "intentWorkspaceError",
  "coverageError",
];

function showError(node, message) {
  node.textContent = message;
  node.classList.remove("hidden");
}

function clearError(node) {
  node.textContent = "";
  node.classList.add("hidden");
}

function extractApiDetail(message) {
  const raw = String(message || "");
  const jsonStart = raw.indexOf("{");
  if (jsonStart === -1) return raw;
  try {
    const parsed = JSON.parse(raw.slice(jsonStart));
    return String(parsed?.detail || raw);
  } catch {
    return raw;
  }
}

function formatReviewBlockedMessage(review) {
  const summary = review?.summary || "Commit gate blocked this change.";
  const conflicts = Array.isArray(review?.conflicts) ? review.conflicts : [];
  const violations = Array.isArray(review?.violations) ? review.violations : [];
  const lines = [summary];
  conflicts.forEach((c) => lines.push(`- Conflict: ${c}`));
  violations.forEach((v) => {
    if (typeof v === "string") {
      lines.push(`- Violation: ${v}`);
    } else {
      lines.push(`- Violation: ${v.rule_id || "rule"} (${v.severity || "error"}): ${v.message || ""}`);
    }
  });
  return lines.join("\n");
}

function formatSaveError(message) {
  const detail = extractApiDetail(message);
  if (detail.startsWith("Workflow conformance failed:")) {
    return "Commit workflow failed due to internal step-order validation. Your YAML was not accepted by workflow execution. Try a smaller rule change, then retry. If it still fails, check Build Activity for workflow-step mismatch details.";
  }
  return detail;
}

function setActiveTab(tabId) {
  const tabs = [
    { id: "projects", btn: el.tabProjectsBtn, panel: el.panelProjects },
    { id: "files", btn: el.tabFilesBtn, panel: el.panelFiles },
    { id: "architecture", btn: el.tabArchitectureBtn, panel: el.panelArchitecture },
    { id: "logs", btn: el.tabLogsBtn, panel: el.panelLogs },
  ];
  tabs.forEach(({ id, btn, panel }) => {
    const active = id === tabId;
    btn?.classList.toggle("active", active);
    panel?.classList.toggle("active", active);
  });
}

async function renderMermaid(node, def, idPrefix) {
  const { svg } = await mermaid.render(`${idPrefix}_${Date.now()}`, def);
  node.innerHTML = svg;
}

function getContext() {
  return getRequestContext();
}

function requireBackend(errorEl) {
  const { base } = getContext();
  if (!base) {
    showError(errorEl, "Backend URL is required.");
    return null;
  }
  return base;
}

function getSelectedProjectId() {
  return (el.projectDbSelect?.value || "").trim();
}

function requireProject(errorEl) {
  const projectId = getSelectedProjectId();
  if (!projectId) {
    showError(errorEl, "Select a project in the Projects tab first.");
    return null;
  }
  return projectId;
}

const intentCtrl = createIntentWorkspaceController({
  backendUrlEl: null,
  projectDbSelectEl: el.projectDbSelect,
  intentFileSelectEl: el.intentFileSelect,
  intentEditorEl: el.intentEditor,
  intentSelectedPathEl: el.intentSelectedPath,
  intentWorkspaceStatusEl: el.intentWorkspaceStatus,
  intentWorkspaceErrorEl: el.intentWorkspaceError,
  intentEditorGutterEl: el.intentEditorGutter,
  intentFileMetaEl: el.intentFileMeta,
  intentFileListEl: el.intentFileList,
  commitErrorsLogEl: el.commitErrorsLog,
  fetchJson,
  showError,
  clearError,
});

const repoCtrl = createProjectRepoController({
  backendUrlEl: null,
  projectDbSelectEl: el.projectDbSelect,
  projectDbStatusEl: el.projectDbStatus,
  projectRepoPathEl: el.projectRepoPath,
  projectRepoResultsEl: el.projectRepoResults,
  intentWorkspaceStatusEl: el.intentWorkspaceStatus,
  intentEditorEl: el.intentEditor,
  intentSelectedPathEl: el.intentSelectedPath,
  fetchJson,
  renderEditorGutter: intentCtrl.renderEditorGutter,
});

setupProjectWizard({
  elements: el,
  postJson,
  repoCtrl,
  loadAndRender,
});

async function loadAndRender() {
  dashboardErrorNodes.forEach((key) => clearError(el[key]));

  const base = requireBackend(el.projectDbStatus);
  const projectId = requireProject(el.projectDbStatus);
  if (!base || !projectId) {
    el.projectDbStatus.textContent = "Select a project and ensure backend URL is set.";
    await intentCtrl.refreshIntentWorkspace();
    return;
  }

  const jsonCache = new Map();
  const jsonlCache = new Map();
  const projectJsonUrl = (artifactType) => `${base}/api/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactType)}`;
  const loadJson = (artifactType) => {
    if (!jsonCache.has(artifactType)) {
      jsonCache.set(
        artifactType,
        fetchJson(projectJsonUrl(artifactType)).then((result) => result.data || {})
      );
    }
    return jsonCache.get(artifactType);
  };
  const loadJsonl = (artifactType) => {
    if (!jsonlCache.has(artifactType)) {
      jsonlCache.set(
        artifactType,
        fetchJson(projectJsonUrl(artifactType)).then((result) => result.data || [])
      );
    }
    return jsonlCache.get(artifactType);
  };
  const withErrorReset = async (errorEl, errorMessage, onError, task) => {
    try {
      await task();
    } catch (err) {
      onError(err);
      showError(errorEl, errorMessage(err));
    }
  };

  await withErrorReset(
    el.systemError,
    (err) => `Unable to load or render SystemGraph.json. (${err.message})`,
    (err) => {
      el.systemGraph.innerHTML = "";
    },
    async () => {
      const systemGraph = await loadJson("system_graph");
      await renderMermaid(el.systemGraph, toSystemMermaid(systemGraph), "systemGraph");
    }
  );

  await withErrorReset(
    el.taskQueueError,
    (err) => `Unable to load TaskQueue.json. (${err.message})`,
    (err) => {
      el.taskQueueSummary.innerHTML = "";
      el.taskQueueNext.innerHTML = "";
    },
    async () => {
      const queue = await loadJson("task_queue");
      renderTaskQueue(el.taskQueueSummary, el.taskQueueNext, queue);
    }
  );

  try {
    const autonomy = await loadJson("autonomy_report");
    renderAutonomy(el.autonomySummary, el.autonomyActions, autonomy);
  } catch (err) {
    showError(el.autonomyError, `Unable to load AutonomyReport.json. (${err.message})`);
    el.autonomySummary.innerHTML = "";
    el.autonomyActions.innerHTML = "";
  }

  try {
    renderExecutorReport(el.executorReport, await loadJson("executor_report"));
  } catch (err) {
    showError(el.executorError, `Unable to load ExecutorReport.json. (${err.message})`);
    el.executorReport.innerHTML = "";
  }

  try {
    renderExecutorLoopReport(el.executorLoopReport, await loadJson("executor_loop_report"));
  } catch {
    el.executorLoopReport.innerHTML = "<p>No executor loop report yet.</p>";
  }

  try {
    const [taskDag, systemState, taskQueue] = await Promise.all([
      loadJson("task_dag"),
      loadJson("system_state"),
      loadJson("task_queue"),
    ]);
    renderHealth(el.health, systemState);
    await renderMermaid(el.taskDag, toDagMermaid(taskDag, taskQueue), "taskDag");
  } catch (err) {
    showError(el.dagError, `Unable to load/render TaskDAG.json. (${err.message})`);
    el.taskDag.innerHTML = "";
  }

  try {
    const [systemGraph, systemState, taskQueue] = await Promise.all([
      loadJson("system_graph"),
      loadJson("system_state"),
      loadJson("task_queue"),
    ]);
    renderBuildCoverage(el.coverageSummary, el.coverageTable, systemGraph, systemState, taskQueue);
  } catch (err) {
    showError(el.coverageError, `Unable to load build coverage view. (${err.message})`);
    el.coverageSummary.innerHTML = "";
    el.coverageTable.innerHTML = "";
  }

  try {
    renderValidationReport(el.validationSummary, el.validationComponents, await loadJson("validation_report"));
  } catch (err) {
    showError(el.validationError, `Unable to load ValidationReport.json. (${err.message})`);
    el.validationSummary.innerHTML = "";
    el.validationComponents.innerHTML = "";
  }

  try {
    const taskRuns = await loadJsonl("task_runs");
    lastTaskRuns = taskRuns;
    renderTaskRuns(el.taskRuns, taskRuns);
    const telemetry = await loadJsonl("flow_telemetry");
    renderActivity(el.activityCurrent, el.activityFeed, taskRuns, telemetry);
    renderTelemetry(el.telemetry, telemetry);
  } catch (err) {
    showError(el.taskRunsError, `Unable to load task runs/telemetry. (${err.message})`);
    el.taskRuns.innerHTML = "";
    el.activityCurrent.innerHTML = "";
    el.activityFeed.innerHTML = "";
    el.telemetry.innerHTML = "";
  }

  el.lastUpdated.textContent = `Last updated: ${new Date().toLocaleTimeString()}`;
  await intentCtrl.refreshIntentWorkspace();
}

el.refreshBtn.addEventListener("click", loadAndRender);
el.autoRefreshBtn.addEventListener("click", () => {
  if (autoRefreshTimer) {
    clearInterval(autoRefreshTimer);
    autoRefreshTimer = null;
    el.autoRefreshBtn.textContent = "Auto Refresh (Off)";
    return;
  }
  autoRefreshTimer = setInterval(loadAndRender, 10000);
  el.autoRefreshBtn.textContent = "Auto Refresh (On)";
});

el.tabProjectsBtn?.addEventListener("click", () => setActiveTab("projects"));
el.tabFilesBtn?.addEventListener("click", () => setActiveTab("files"));
el.tabArchitectureBtn?.addEventListener("click", () => setActiveTab("architecture"));
el.tabLogsBtn?.addEventListener("click", () => setActiveTab("logs"));
el.projectDbRefreshBtn?.addEventListener("click", repoCtrl.refreshDbProjects);
el.projectDbLoadLatestBtn?.addEventListener("click", async () => {
  const { base, token } = getContext();
  const projectId = getSelectedProjectId();
  if (!base || !projectId) {
    el.projectDbStatus.textContent = "Select a project first.";
    return;
  }
  const button = el.projectDbLoadLatestBtn;
  const original = button.textContent || "Load Selected Snapshot";
  button.disabled = true;
  try {
    button.textContent = "Loading snapshot...";
    const loaded = await repoCtrl.loadLatestSnapshotForSelectedProject();
    if (!loaded?.ok) return;
    // Always refresh UI from whatever is already in DB, even before verification.
    await loadAndRender();
    button.textContent = "Running verification...";
    const result = await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/generate`, token, {
      commit_sha: `ui-load-snapshot-${Date.now()}`,
      changed_files: [],
    });
    el.projectDbStatus.textContent = `Snapshot ${loaded.snapshot_id} loaded and verified. Run ID: ${result.run_id || "-"}.`;
    await loadAndRender();
  } catch (err) {
    el.projectDbStatus.textContent = `Load+verify failed: ${err.message}`;
    // Still refresh panels so intent files and existing artifacts/logs are visible.
    await loadAndRender();
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
});
el.projectDbSelect?.addEventListener("change", async () => {
  await intentCtrl.refreshIntentWorkspace();
  await loadAndRender();
});
el.projectRepoBrowseBtn?.addEventListener("click", async () => repoCtrl.browseProjectRepoPath());
el.projectRepoOpenFileBtn?.addEventListener("click", repoCtrl.openProjectRepoFile);
el.intentLoadBtn?.addEventListener("click", intentCtrl.loadSelectedIntentFile);

el.generateNowBtn?.addEventListener("click", async () => {
  clearError(el.intentWorkspaceError);
  const base = requireBackend(el.intentWorkspaceError);
  const projectId = requireProject(el.intentWorkspaceError);
  if (!base) return;
  if (!projectId) return;
  const { token } = getContext();
  el.generateNowBtn.disabled = true;
  try {
    const result = await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/generate`, token, {
      commit_sha: `ui-generate-${Date.now()}`,
      changed_files: [],
    });
    el.intentWorkspaceStatus.innerHTML = `<p><strong>Generated:</strong> ${result.run_id || "ok"}</p>`;
    await loadAndRender();
  } catch (err) {
    showError(el.intentWorkspaceError, `Generate failed: ${err.message}`);
    setActiveTab("files");
  } finally {
    el.generateNowBtn.disabled = false;
  }
});

el.runTickBtn.addEventListener("click", async () => {
  clearError(el.autonomyError);
  const base = requireBackend(el.autonomyError);
  const projectId = requireProject(el.autonomyError);
  if (!base) return;
  if (!projectId) return;
  const { token } = getContext();
  el.runTickBtn.disabled = true;
  try {
    await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/autonomy/tick`, token, {
      commit_sha: `ui-tick-${Date.now()}`,
      changed_files: [],
    });
    await loadAndRender();
  } catch (err) {
    showError(el.autonomyError, `Autonomy tick failed: ${err.message}`);
  } finally {
    el.runTickBtn.disabled = false;
  }
});

async function postSimple(url, body, errorEl, btn, messagePrefix) {
  clearError(errorEl);
  const base = requireBackend(errorEl);
  const projectId = requireProject(errorEl);
  if (!base) return;
  if (!projectId) return;
  const { token } = getContext();
  btn.disabled = true;
  try {
    await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}${url}`, token, body);
    await loadAndRender();
  } catch (err) {
    showError(errorEl, `${messagePrefix}: ${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

el.claimNextBtn?.addEventListener("click", () => postSimple("/tasks/claim-next", {}, el.activityError, el.claimNextBtn, "Claim next failed"));

el.completeRunningBtn?.addEventListener("click", async () => {
  const running = [...lastTaskRuns].reverse().find((r) => r.status === "Running");
  if (!running) return showError(el.activityError, "No running task found to complete.");
  return postSimple(
    "/tasks/complete",
    { task_id: running.taskId, module_id: running.moduleId, passed: true, violations: [] },
    el.activityError,
    el.completeRunningBtn,
    "Complete running failed"
  );
});

el.executorRunOnceBtn?.addEventListener("click", () =>
  postSimple("/executor/run-once", {}, el.executorError, el.executorRunOnceBtn, "Executor run once failed")
);
el.executorRunLoopBtn?.addEventListener("click", () =>
  postSimple("/executor/run-loop", { max_steps: 3, stop_on_failure: true }, el.executorError, el.executorRunLoopBtn, "Executor run loop failed")
);

el.intentSaveBtn?.addEventListener("click", async () => {
  clearError(el.intentWorkspaceError);
  const { base, token } = getContext();
  const projectId = requireProject(el.intentWorkspaceError);
  const filePath = (el.intentFileSelect.value || "").trim();
  if (!base || !projectId || !filePath) return showError(el.intentWorkspaceError, "Select project and file before saving.");
  if (!filePath.endsWith(".yaml") || !filePath.startsWith("harness/")) {
    return showError(el.intentWorkspaceError, "Save workflow only supports harness YAML intent files.");
  }
  const originalLabel = el.intentSaveBtn.textContent || "Save (Run Commit Workflow)";
  el.intentSaveBtn.disabled = true;
  try {
    el.intentSaveBtn.textContent = "Saving draft...";
    const draft = await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/intents/drafts`, token, {
      file_path: filePath,
      content: el.intentEditor.value || "",
    });

    const draftId = draft?.draft_id;
    if (!draftId) {
      throw new Error("Draft ID missing from save response.");
    }

    el.intentSaveBtn.textContent = "Running commit review...";
    const review = await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/intents/drafts/review`, token, {
      draft_id: draftId,
    });

    if (!review?.allow_commit) {
      const blockedMessage = formatReviewBlockedMessage(review);
      showError(el.intentWorkspaceError, blockedMessage);
      const summary = review?.summary || "Commit gate blocked this change.";
      el.intentWorkspaceStatus.innerHTML = `<p><strong>Save blocked:</strong> ${summary}</p><p><strong>Draft ID:</strong> ${draftId}</p>`;
      return;
    }

    el.intentSaveBtn.textContent = "Applying + running workflow...";
    const applied = await postJson(`${base}/api/projects/${encodeURIComponent(projectId)}/intents/drafts/apply`, token, {
      draft_id: draftId,
      override: false,
    });
    if (!applied?.applied) {
      const blockedReason = applied?.blocked_reason || "apply_blocked";
      const action = applied?.user_action_required || "Fix conflicts and retry save.";
      showError(el.intentWorkspaceError, `Save failed (${blockedReason}). ${action}`);
      el.intentWorkspaceStatus.innerHTML = `<p><strong>Save failed:</strong> ${blockedReason}</p><p><strong>Draft ID:</strong> ${draftId}</p>`;
      return;
    }

    el.intentWorkspaceStatus.innerHTML = `
      <p><strong>Saved:</strong> ${filePath}</p>
      <p><strong>Draft ID:</strong> ${draftId}</p>
      <p><strong>Commit workflow run ID:</strong> ${applied.run_id || "-"}</p>
    `;
    await intentCtrl.refreshIntentWorkspace();
    await loadAndRender();
  } catch (err) {
    showError(el.intentWorkspaceError, `Save failed: ${formatSaveError(err.message)}`);
  } finally {
    el.intentSaveBtn.disabled = false;
    el.intentSaveBtn.textContent = originalLabel;
  }
});

el.intentEditor.addEventListener("input", intentCtrl.renderEditorGutter);
el.intentEditor.addEventListener("scroll", () => {
  el.intentEditorGutter.scrollTop = el.intentEditor.scrollTop;
});

setActiveTab("projects");
intentCtrl.renderEditorGutter();
loadAndRender();
repoCtrl.refreshDbProjects();

