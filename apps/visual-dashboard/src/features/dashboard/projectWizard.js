import { getRequestContext } from "./requestContext";

const PRESETS = {
  "python-fastapi + javascript-vite + postgresql": {
    modules: "api, ui, data, runtime",
    rules: "Prefer typed contracts, keep endpoints project-scoped, enforce commit validation.",
  },
  "python-fastapi + react + postgresql": {
    modules: "api, web, data, auth",
    rules: "Strict API schemas, isolate side effects, keep services composable.",
  },
  "node-express + react + postgres": {
    modules: "api, web, data, jobs",
    rules: "Thin controllers, service layer ownership, safe migrations only.",
  },
};

export function setupProjectWizard({ elements, postJson, repoCtrl, loadAndRender }) {
  const modal = elements.projectWizardModal;
  const proposalOut = document.getElementById("project-wizard-proposal-output");
  const statusEl = document.getElementById("project-wizard-status");
  const fileProgressEl = document.getElementById("project-wizard-file-progress");
  const step1 = document.getElementById("project-wizard-step-1");
  const step2 = document.getElementById("project-wizard-step-2");
  const step3 = document.getElementById("project-wizard-step-3");
  const presetButtons = Array.from(document.querySelectorAll("[data-tech-preset]"));
  const wizardTabButtons = Array.from(document.querySelectorAll("[data-wizard-step]"));
  let progressTicker = null;
  let progressIndex = -1;

  function v(id) {
    return (document.getElementById(id)?.value || "").trim();
  }

  function hasProposal() {
    return Boolean(proposalOut?.dataset?.proposal);
  }

  function showStep(step) {
    if (step > 1 && !hasProposal()) {
      setWizardStatus("Generate AI proposal first.");
      return;
    }
    step1?.classList.toggle("hidden", step !== 1);
    step2?.classList.toggle("hidden", step !== 2);
    step3?.classList.toggle("hidden", step !== 3);
    wizardTabButtons.forEach((btn) => {
      const btnStep = Number(btn.getAttribute("data-wizard-step") || 1);
      const active = btnStep === step;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
  }

  function open() {
    const inputName = (elements.projectCreateName?.value || "HarnessHub Project").trim();
    const wizardNameEl = document.getElementById("project-wizard-name");
    if (wizardNameEl) wizardNameEl.value = inputName;
    syncPresetSelection();
    showStep(1);
    if (proposalOut) {
      proposalOut.dataset.proposal = "";
      proposalOut.textContent = "";
    }
    if (fileProgressEl) {
      fileProgressEl.classList.add("hidden");
      fileProgressEl.innerHTML = "";
    }
    modal?.classList.remove("hidden");
  }

  function close() {
    stopProgressTicker();
    modal?.classList.add("hidden");
  }

  function setWizardStatus(message, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = message || "";
    statusEl.classList.toggle("hidden", !message);
    statusEl.classList.toggle("error", Boolean(isError));
  }

  function buildPlannedFiles(req, proposal) {
    const files = Array.isArray(proposal?.proposed_folder_structure) ? [...proposal.proposed_folder_structure] : [];
    const ruleOnly = files
      .map((p) => String(p || "").trim().replace(/^\/+/, ""))
      .filter((p) => p.endsWith(".yaml"))
      .filter(
        (p) =>
          p === "harness/system.yaml" ||
          p === "harness/rules.global.yaml" ||
          p === "harness/workflows/execution.yaml" ||
          (p.startsWith("harness/modules/") && p.endsWith("/module.yaml"))
      );
    const modules = Array.isArray(proposal?.proposed_modules) && proposal.proposed_modules.length ? proposal.proposed_modules : req.modules;
    (modules || []).forEach((m) => {
      const slug = String(m || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
      if (!slug) return;
      const p = `harness/modules/${slug}/module.yaml`;
      if (!ruleOnly.includes(p)) ruleOnly.push(p);
    });
    if (!ruleOnly.includes("harness/system.yaml")) ruleOnly.push("harness/system.yaml");
    if (!ruleOnly.includes("harness/rules.global.yaml")) ruleOnly.push("harness/rules.global.yaml");
    if (!ruleOnly.includes("harness/workflows/execution.yaml")) ruleOnly.push("harness/workflows/execution.yaml");
    return ruleOnly.slice(0, 24);
  }

  function renderFileProgress(files, stateByPath) {
    if (!fileProgressEl) return;
    fileProgressEl.classList.toggle("hidden", files.length === 0);
    fileProgressEl.innerHTML =
      `<p><strong>File fill status (live):</strong></p>` +
      `<ul>${files
        .map((path) => {
          const state = stateByPath[path] || "pending";
          return `<li class="file-state-${state}"><span>${path}</span><strong>${state}</strong></li>`;
        })
        .join("")}</ul>`;
  }

  function stopProgressTicker() {
    if (progressTicker) {
      clearInterval(progressTicker);
      progressTicker = null;
    }
    progressIndex = -1;
  }

  function applyPreset() {
    const preset = v("project-wizard-tech-stack");
    const data = PRESETS[preset];
    if (!data) return;
    const modules = document.getElementById("project-wizard-modules");
    const rules = document.getElementById("project-wizard-rules");
    if (modules && !modules.value.trim()) modules.value = data.modules;
    if (rules && !rules.value.trim()) rules.value = data.rules;
  }

  function applyPresetValue(preset) {
    const stackInput = document.getElementById("project-wizard-tech-stack");
    if (stackInput) stackInput.value = preset;
    applyPreset();
    syncPresetSelection();
  }

  function syncPresetSelection() {
    const selected = v("project-wizard-tech-stack");
    presetButtons.forEach((btn) => {
      const preset = btn.getAttribute("data-tech-preset") || "";
      btn.classList.toggle("active", preset === selected);
      btn.setAttribute("aria-pressed", preset === selected ? "true" : "false");
    });
  }

  function payload() {
    return {
      name: v("project-wizard-name") || "HarnessHub Project",
      project_structure: v("project-wizard-structure") || "modular-monorepo",
      modules: v("project-wizard-modules")
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
      tech_stack: v("project-wizard-tech-stack"),
      description: v("project-wizard-description"),
      rules: v("project-wizard-rules"),
      line_limit: Number(v("project-wizard-line-limit") || 500),
      function_length_limit: Number(v("project-wizard-fn-limit") || 80),
      lint_rules: v("project-wizard-lint-rules"),
      module_split_rules: v("project-wizard-module-split-rules"),
      preset: v("project-wizard-tech-stack"),
    };
  }

  async function generateProposal() {
    const { base, token } = getRequestContext();
    if (!base) return;
    const req = payload();
    if (!req.description) {
      elements.projectDbStatus.textContent = "Project description is required.";
      return;
    }
    const button = document.getElementById("project-wizard-generate");
    const original = button?.textContent || "Generate AI Proposal";
    const timeoutMs = 120000;
    let timer = null;
    const start = Date.now();
    if (button) button.disabled = true;
    setWizardStatus("Generating AI proposal...");
    if (fileProgressEl) {
      fileProgressEl.classList.add("hidden");
      fileProgressEl.innerHTML = "";
    }
    timer = setInterval(() => {
      const elapsedSec = Math.floor((Date.now() - start) / 1000);
      const remainingSec = Math.max(0, Math.ceil(timeoutMs / 1000) - elapsedSec);
      if (button) button.textContent = `Generating... ${elapsedSec}s`;
      setWizardStatus(`Generating AI proposal... ${elapsedSec}s elapsed (${remainingSec}s until timeout)`);
    }, 1000);
    try {
      const data = await postJson(`${base}/api/projects/wizard/proposal`, token, req, timeoutMs);
      proposalOut.textContent =
        `Modules:\n- ${(data.proposed_modules || []).join("\n- ") || "(none)"}\n\n` +
        `Folders:\n- ${(data.proposed_folder_structure || []).join("\n- ") || "(none)"}\n\n` +
        `Rationale:\n${data.rationale || "-"}`;
      proposalOut.dataset.proposal = JSON.stringify(data);
      showStep(2);
      setWizardStatus("Proposal generated. Review and create.");
      elements.projectDbStatus.textContent = "Proposal generated. Review and create.";
    } catch (err) {
      setWizardStatus(`Proposal failed: ${err.message}`, true);
      elements.projectDbStatus.textContent = `Proposal failed: ${err.message}`;
    } finally {
      if (timer) clearInterval(timer);
      if (button) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  async function createFromProposal() {
    const { base, token } = getRequestContext();
    if (!base) return;
    const req = payload();
    const proposal = proposalOut.dataset.proposal ? JSON.parse(proposalOut.dataset.proposal) : {};
    const button = document.getElementById("project-wizard-create");
    const original = button?.textContent || "Create Project";
    const timeoutMs = 600000;
    let timer = null;
    const start = Date.now();
    if (button) button.disabled = true;
    showStep(3);
    setWizardStatus("Creating project and scaffolding modules...");
    const plannedFiles = buildPlannedFiles(req, proposal);
    const fileStates = {};
    plannedFiles.forEach((f) => {
      fileStates[f] = "pending";
    });
    renderFileProgress(plannedFiles, fileStates);
    stopProgressTicker();
    progressTicker = setInterval(() => {
      if (!plannedFiles.length) return;
      if (progressIndex >= 0 && progressIndex < plannedFiles.length && fileStates[plannedFiles[progressIndex]] !== "done") {
        fileStates[plannedFiles[progressIndex]] = "pending";
      }
      progressIndex = (progressIndex + 1) % plannedFiles.length;
      if (fileStates[plannedFiles[progressIndex]] !== "done") {
        fileStates[plannedFiles[progressIndex]] = "filling";
      }
      renderFileProgress(plannedFiles, fileStates);
    }, 900);
    timer = setInterval(() => {
      const elapsedSec = Math.floor((Date.now() - start) / 1000);
      const remainingSec = Math.max(0, Math.ceil(timeoutMs / 1000) - elapsedSec);
      if (button) button.textContent = `Creating... ${elapsedSec}s`;
      const phase = elapsedSec < 6 ? "Scaffold" : "AI fill";
      setWizardStatus(`Creating project (${phase})... ${elapsedSec}s elapsed (${remainingSec}s until timeout)`);
    }, 1000);
    elements.projectDbStatus.textContent = "Creating project...";
    try {
      const created = await postJson(
        `${base}/api/projects/wizard/create`,
        token,
        {
          ...req,
          proposal,
          modules: proposal.proposed_modules || req.modules,
        },
        timeoutMs
      );
      stopProgressTicker();
      plannedFiles.forEach((f) => {
        fileStates[f] = "done";
      });
      renderFileProgress(plannedFiles, fileStates);
      await repoCtrl.refreshDbProjects();
      if (elements.projectDbSelect && created?.project_id) {
        elements.projectDbSelect.value = created.project_id;
      }
      if (elements.projectCreateName) {
        elements.projectCreateName.value = req.name;
      }
      await loadAndRender();
      elements.projectDbStatus.textContent = `Project created: ${created.name}. Modules: ${created.module_count || 0}.`;
      setWizardStatus(`Project created: ${created.name}. Modules: ${created.module_count || 0}.`);
      close();
    } catch (err) {
      stopProgressTicker();
      if (progressIndex >= 0 && progressIndex < plannedFiles.length) {
        fileStates[plannedFiles[progressIndex]] = "error";
      }
      renderFileProgress(plannedFiles, fileStates);
      setWizardStatus(`Project create failed: ${err.message}`, true);
      elements.projectDbStatus.textContent = `Project create failed: ${err.message}`;
    } finally {
      if (timer) clearInterval(timer);
      stopProgressTicker();
      if (button) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  elements.projectCreateBtn?.addEventListener("click", open);
  elements.projectWizardCloseTopBtn?.addEventListener("click", close);
  elements.projectWizardCancelBtn?.addEventListener("click", close);
  elements.projectWizardModal?.addEventListener("click", (event) => {
    if (event.target === elements.projectWizardModal) close();
  });
  document.getElementById("project-wizard-tech-stack")?.addEventListener("blur", () => {
    applyPreset();
    syncPresetSelection();
  });
  presetButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const preset = btn.getAttribute("data-tech-preset");
      if (preset) applyPresetValue(preset);
    });
  });
  document.getElementById("project-wizard-generate")?.addEventListener("click", generateProposal);
  document.getElementById("project-wizard-back-to-details")?.addEventListener("click", () => showStep(1));
  document.getElementById("project-wizard-next-to-create")?.addEventListener("click", () => showStep(3));
  document.getElementById("project-wizard-back-to-proposal")?.addEventListener("click", () => showStep(2));
  document.getElementById("project-wizard-create")?.addEventListener("click", createFromProposal);
  wizardTabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const step = Number(btn.getAttribute("data-wizard-step") || 1);
      showStep(step);
    });
  });
}
