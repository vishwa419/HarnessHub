function tableOrEmpty(rowsHtml, emptyHtml) {
  return rowsHtml || emptyHtml;
}

export function renderHealth(healthEl, systemState) {
  const health = systemState?.health || {};
  healthEl.innerHTML = `
    <h2>System Health</h2>
    <div class="kpis">
      <div class="kpi"><strong>Validated %</strong><div>${health.validatedPct ?? 0}</div></div>
      <div class="kpi"><strong>In Progress</strong><div>${health.inProgressCount ?? 0}</div></div>
      <div class="kpi"><strong>Violating</strong><div>${health.violatingCount ?? 0}</div></div>
    </div>
  `;
}

export function renderValidationReport(validationSummaryEl, validationComponentsEl, report) {
  const overallClass = report?.overallPassed ? "ok" : "bad";
  const overallText = report?.overallPassed ? "PASS" : "FAIL";
  validationSummaryEl.innerHTML = `
    <p><strong>Pipeline:</strong> ${report?.pipeline || "unknown"}</p>
    <p><strong>Generated:</strong> ${report?.generatedAt || "unknown"}</p>
    <p><strong>Overall:</strong> <span class="${overallClass}">${overallText}</span></p>
  `;
  const components = report?.components || [];
  validationComponentsEl.innerHTML = `
    <table>
      <thead>
        <tr><th>Component</th><th>Status</th><th>Checks</th></tr>
      </thead>
      <tbody>
        ${components
          .map((c) => {
            const klass = c.passed ? "ok" : "bad";
            const status = c.passed ? "PASS" : "FAIL";
            const checks = (c.checks || []).map((ch) => `${ch.id}: ${ch.passed ? "pass" : "fail"}`).join("<br>");
            return `<tr><td>${c.componentId}</td><td class="${klass}">${status}</td><td>${checks}</td></tr>`;
          })
          .join("")}
      </tbody>
    </table>
  `;
}

export function renderTaskRuns(taskRunsEl, rows) {
  const recent = rows.slice(-10).reverse();
  const rowsHtml = recent
    .map(
      (r) =>
        `<tr><td>${r.timestamp || "-"}</td><td>${r.taskId || "-"}</td><td>${r.moduleId || "-"}</td><td>${r.status || "-"}</td><td>${String(r.blocked ?? "-")}</td></tr>`
    )
    .join("");
  taskRunsEl.innerHTML = `
    <table>
      <thead>
        <tr><th>Time</th><th>Task</th><th>Module</th><th>Status</th><th>Blocked</th></tr>
      </thead>
      <tbody>
        ${tableOrEmpty(rowsHtml, "<tr><td colspan='5'>No task runs yet.</td></tr>")}
      </tbody>
    </table>
  `;
}

export function renderTelemetry(telemetryEl, rows) {
  const recent = rows.slice(-12).reverse();
  const rowsHtml = recent
    .map((r) => {
      const refs = r.refs ? Object.entries(r.refs).map(([k, v]) => `${k}=${v}`).join(", ") : "-";
      return `<tr><td>${r.timestamp || "-"}</td><td>${r.type || "-"}</td><td>${refs}</td></tr>`;
    })
    .join("");
  telemetryEl.innerHTML = `
    <table>
      <thead><tr><th>Time</th><th>Event</th><th>Refs</th></tr></thead>
      <tbody>
        ${tableOrEmpty(rowsHtml, "<tr><td colspan='3'>No telemetry events yet.</td></tr>")}
      </tbody>
    </table>
  `;
}

export function renderActivity(activityCurrentEl, activityFeedEl, taskRuns, telemetry) {
  const latestRun = [...taskRuns].reverse().find((r) => r.status === "Running");
  activityCurrentEl.innerHTML = latestRun
    ? `<p><strong>Currently running:</strong> ${latestRun.taskId} (${latestRun.moduleId}) by ${latestRun.actor || "system"}</p>`
    : "<p><strong>Currently running:</strong> none</p>";

  const merged = [
    ...taskRuns.map((r) => ({
      ts: r.timestamp || "",
      kind: "task_run",
      label: `${r.taskId || "-"} -> ${r.status || "-"}`,
      details: `module=${r.moduleId || "-"}, blocked=${String(r.blocked ?? "-")}`,
    })),
    ...telemetry.map((t) => ({
      ts: t.timestamp || "",
      kind: "event",
      label: t.type || "-",
      details: t.refs ? Object.entries(t.refs).map(([k, v]) => `${k}=${v}`).join(", ") : "-",
    })),
  ]
    .sort((a, b) => (a.ts < b.ts ? 1 : -1))
    .slice(0, 25);

  activityFeedEl.innerHTML = `
    <table>
      <thead><tr><th>Time</th><th>Type</th><th>Label</th><th>Details</th></tr></thead>
      <tbody>
        ${tableOrEmpty(
          merged.map((m) => `<tr><td>${m.ts}</td><td>${m.kind}</td><td>${m.label}</td><td>${m.details}</td></tr>`).join(""),
          "<tr><td colspan='4'>No activity yet.</td></tr>"
        )}
      </tbody>
    </table>
  `;
}

export function renderTaskQueue(taskQueueSummaryEl, taskQueueNextEl, queue) {
  const s = queue?.summary || {};
  taskQueueSummaryEl.innerHTML = `
    <div class="kpis">
      <div class="kpi"><strong>Ready</strong><div>${s.ready ?? 0}</div></div>
      <div class="kpi"><strong>Blocked</strong><div>${s.blocked ?? 0}</div></div>
      <div class="kpi"><strong>Running</strong><div>${s.running ?? 0}</div></div>
      <div class="kpi"><strong>Done</strong><div>${s.done ?? 0}</div></div>
      <div class="kpi"><strong>Failed</strong><div>${s.failed ?? 0}</div></div>
    </div>
  `;
  const next = queue?.nextTaskIds || [];
  taskQueueNextEl.innerHTML = `
    <p><strong>Next executable tasks:</strong></p>
    <ul>${next.length ? next.map((id) => `<li>${id}</li>`).join("") : "<li>No ready tasks</li>"}</ul>
  `;
}

export function renderBuildCoverage(coverageSummaryEl, coverageTableEl, systemGraph, systemState, taskQueue) {
  const nodes = systemGraph?.nodes || [];
  const stateByNode = {};
  (systemState?.nodes || []).forEach((n) => {
    if (n?.nodeId) stateByNode[n.nodeId] = n;
  });
  const queueByModule = {};
  (taskQueue?.items || []).forEach((item) => {
    if (item?.moduleId) queueByModule[item.moduleId] = item;
  });
  const done = Object.values(queueByModule).filter((x) => x.status === "Done").length;
  const failed = Object.values(queueByModule).filter((x) => x.status === "Failed").length;
  const ready = Object.values(queueByModule).filter((x) => x.status === "Ready").length;
  const blocked = Object.values(queueByModule).filter((x) => x.status === "Blocked").length;
  coverageSummaryEl.innerHTML = `
    <div class="kpis">
      <div class="kpi"><strong>Modules</strong><div>${nodes.length}</div></div>
      <div class="kpi"><strong>Done</strong><div>${done}</div></div>
      <div class="kpi"><strong>Ready</strong><div>${ready}</div></div>
      <div class="kpi"><strong>Blocked</strong><div>${blocked}</div></div>
      <div class="kpi"><strong>Failed</strong><div>${failed}</div></div>
    </div>
  `;
  coverageTableEl.innerHTML = `
    <table>
      <thead><tr><th>Module</th><th>System State</th><th>Queue Status</th><th>Task</th></tr></thead>
      <tbody>
        ${
          nodes.length
            ? nodes
                .map((node) => {
                  const moduleId = node.nodeId;
                  const stateNode = stateByNode[moduleId] || {};
                  const queueItem = queueByModule[moduleId] || {};
                  return `<tr><td>${moduleId}</td><td>${stateNode.state || "NotImplemented"}</td><td>${queueItem.status || "NotQueued"}</td><td>${queueItem.taskId || stateNode.lastTaskId || "-"}</td></tr>`;
                })
                .join("")
            : "<tr><td colspan='4'>No module coverage available.</td></tr>"
        }
      </tbody>
    </table>
  `;
}

export function renderAutonomy(autonomySummaryEl, autonomyActionsEl, report) {
  const okClass = report?.overallPassed ? "ok" : "bad";
  autonomySummaryEl.innerHTML = `
    <p><strong>Overall validated:</strong> <span class="${okClass}">${report?.overallPassed ? "yes" : "no"}</span></p>
    <p><strong>Generated:</strong> ${report?.generatedAt || "unknown"}</p>
    <p><strong>Actions:</strong> ${(report?.actions || []).length}</p>
  `;
  const actions = report?.actions || [];
  autonomyActionsEl.innerHTML = `
    <table>
      <thead><tr><th>Priority</th><th>Module</th><th>Title</th><th>Rationale</th></tr></thead>
      <tbody>
        ${
          actions.length
            ? actions
                .map((a) => `<tr><td>${a.priority || "-"}</td><td>${a.module_id || "-"}</td><td>${a.title || "-"}</td><td>${a.rationale || "-"}</td></tr>`)
                .join("")
            : "<tr><td colspan='4'>No suggested actions yet. Run an autonomy tick.</td></tr>"
        }
      </tbody>
    </table>
  `;
}

export function renderExecutorReport(executorReportEl, report) {
  if (!report) {
    executorReportEl.innerHTML = "<p>No executor report yet.</p>";
    return;
  }
  const decision = report.decision || {};
  executorReportEl.innerHTML = `
    <p><strong>Run ID:</strong> ${report.runId || "-"}</p>
    <p><strong>Executed:</strong> ${String(report.executed ?? false)}</p>
    <p><strong>Status:</strong> ${report.status || "-"}</p>
    <p><strong>Task:</strong> ${report.task ? `${report.task.taskId} (${report.task.moduleId})` : "none"}</p>
    <p><strong>Summary:</strong> ${decision.summary || "-"}</p>
    <p><strong>Violations:</strong> ${(decision.violations || []).length}</p>
  `;
}

export function renderExecutorLoopReport(executorLoopReportEl, report) {
  if (!report) {
    executorLoopReportEl.innerHTML = "<p>No executor loop report yet.</p>";
    return;
  }
  const runs = report.runs || [];
  executorLoopReportEl.innerHTML = `
    <p><strong>Loop ID:</strong> ${report.loopId || "-"}</p>
    <p><strong>Steps Executed:</strong> ${report.stepsExecuted ?? 0}</p>
    <p><strong>Stopped Reason:</strong> ${report.stoppedReason || "-"}</p>
    <p><strong>Runs:</strong> ${runs.length}</p>
  `;
}

