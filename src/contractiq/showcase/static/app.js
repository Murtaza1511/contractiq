const FIELD_ORDER = [
  "Document Name",
  "Parties",
  "Agreement Date",
  "Effective Date",
  "Expiration Date",
  "Renewal Term",
  "Notice Period To Terminate Renewal",
  "Governing Law",
  "Anti-Assignment",
  "Cap On Liability",
  "Termination For Convenience",
  "License Grant",
  "Audit Rights",
];

const STATUS_COPY = {
  queued: "Waiting to start",
  reserved: "Preparing",
  running: "Reading the contract",
  completed: "Ready to review",
  failed: "Could not finish",
  outcome_unknown: "Outcome uncertain",
};

const FIELD_STATE_COPY = {
  present: "Found",
  absent: "Not found",
  evidence_unsupported: "Evidence not supported",
  extraction_failed: "Could not extract",
  not_evaluated: "Not evaluated",
};

const ISSUE_COPY = {
  value_not_in_evidence: "The extracted value does not appear in the quoted clause.",
  evidence_missing: "A quoted passage could not be found in the document.",
  schema_invalid: "The extraction did not match the expected field format.",
  extraction_failed: "The extraction could not be completed.",
  needs_ocr: "This document needs OCR before it can be read.",
  parser_error: "The document could not be parsed.",
  unreadable: "The document text could not be read.",
  inferred: "A value appears to have been inferred rather than quoted.",
  not_evaluated: "This check was not evaluated.",
};

const state = {
  session: null,
  documents: [],
  selectedFile: null,
  uploadError: "",
  busy: false,
  pollTimer: null,
};

const main = document.getElementById("main");
const pageTitle = document.getElementById("page-title");
const pageKicker = document.getElementById("page-kicker");
const sessionStatus = document.getElementById("session-status");
const liveRegion = document.getElementById("live-region");

function announce(message) {
  liveRegion.textContent = message;
}

function setBusy(busy) {
  state.busy = busy;
  document.querySelectorAll("[data-busy]").forEach((node) => {
    node.disabled = busy;
  });
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.method && options.method !== "GET") {
    headers.set("X-ContractIQ-Showcase", "1");
  }
  const response = await fetch(path, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const message = payload && payload.error ? payload.error.message : "The request could not be completed.";
    const error = new Error(message);
    error.status = response.status;
    error.code = payload && payload.error ? payload.error.code : "request_failed";
    throw error;
  }
  return payload;
}

function formatBytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function formatWhen(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatValue(value) {
  if (value === null || value === undefined || value === "") return "Not found";
  if (Array.isArray(value)) return value.join("; ");
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const date = new Date(`${value}T00:00:00`);
    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat(undefined, { dateStyle: "long" }).format(date);
    }
  }
  return String(value);
}

function statusLabel(status) {
  return STATUS_COPY[status] || status || "Not started";
}

function fieldStateLabel(stateName) {
  return FIELD_STATE_COPY[stateName] || stateName;
}

function route() {
  const hash = location.hash.replace(/^#/, "") || "/";
  const parts = hash.split("/").filter(Boolean);
  if (parts[0] === "upload") return { name: "upload" };
  if (parts[0] === "documents" && parts[1] && parts[2] === "progress") {
    return { name: "progress", extractionId: parts[1] };
  }
  if (parts[0] === "extractions" && parts[1]) return { name: "progress", extractionId: parts[1] };
  if (parts[0] === "results" && parts[1]) return { name: "results", extractionId: parts[1] };
  return { name: "dashboard" };
}

function setNav(name) {
  document.querySelectorAll("[data-nav]").forEach((link) => {
    const current = link.getAttribute("data-nav") === name;
    if (current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function setPage(kicker, title) {
  pageKicker.textContent = kicker;
  pageTitle.textContent = title;
}

function renderError(error) {
  main.innerHTML = `<section class="panel"><div class="banner error">${escapeHtml(error.message)}</div><div class="actions"><a class="btn secondary" href="#/">Back to workspace</a></div></section>`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function loadSession() {
  state.session = await api("/showcase/session");
  sessionStatus.textContent = "";
}

async function loadDocuments() {
  const payload = await api("/showcase/documents");
  state.documents = payload.documents || [];
}

function documentAction(document) {
  const extraction = document.extraction;
  if (extraction && extraction.status === "completed") {
    return `<a href="#/results/${extraction.extraction_id}">Review</a>`;
  }
  if (extraction) {
    return `<a href="#/extractions/${extraction.extraction_id}">View progress</a>`;
  }
  return `<button class="btn secondary" data-extract="${document.document_id}" data-busy>Extract terms</button>`;
}

function renderDashboard() {
  setPage("Workspace", "Your contracts");
  setNav("dashboard");
  const rows = state.documents.map((document) => {
    const extraction = document.extraction;
    const status = extraction ? extraction.status : "";
    return `<tr>
      <td>${escapeHtml(document.filename)}<div class="muted">${formatBytes(document.byte_size)}</div></td>
      <td>${formatWhen(document.created_at)}</td>
      <td><span class="status ${escapeHtml(status)}">${escapeHtml(statusLabel(status))}</span></td>
      <td>${documentAction(document)}</td>
    </tr>`;
  }).join("");
  main.innerHTML = `
    <section class="intro">
      <h2>Review the terms that matter, with the clauses behind them</h2>
      <p>Add an agreement to extract key contractual information, then check each finding against the supporting passage in the document.</p>
      <div class="actions">
        <a class="btn" href="#/upload">Add a contract</a>
        <button class="btn secondary" id="run-sample" data-busy>Try a sample agreement</button>
      </div>
    </section>
    <section class="panel">
      <div class="field-head">
        <h2>Recent contracts</h2>
        ${state.documents.length ? `<a href="#/upload">Add another</a>` : ""}
      </div>
      ${state.documents.length === 0
        ? `<p class="empty">Your workspace is empty. Add a contract to get started.</p>`
        : `<table class="table"><thead><tr><th>Contract</th><th>Added</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table>`}
    </section>
  `;
  const sample = document.getElementById("run-sample");
  if (sample) sample.addEventListener("click", runSample);
  main.querySelectorAll("[data-extract]").forEach((button) => {
    button.addEventListener("click", () => startExtraction(button.getAttribute("data-extract")));
  });
}

function renderUpload() {
  setPage("Add contract", "Bring a contract into your workspace");
  setNav("upload");
  const file = state.selectedFile;
  main.innerHTML = `
    <section class="panel stack">
      <div>
        <p class="muted">Upload an agreement to extract its key terms and review the evidence behind each finding.</p>
      </div>
      <div class="dropzone" id="dropzone" tabindex="0" role="button" aria-label="Drop a PDF here or press Enter to choose a file">
        <h3>Drop a PDF here</h3>
        <p class="muted">or choose a file from your computer</p>
        <input id="file-input" type="file" accept="application/pdf,.pdf" hidden />
        <div class="actions" style="justify-content:center">
          <button class="btn secondary" id="choose-file" type="button" data-busy>Choose file</button>
          <button class="btn" id="upload-file" type="button" data-busy ${file ? "" : "disabled"}>Upload contract</button>
        </div>
        ${file
          ? `<p class="file-chip">${escapeHtml(file.name)} · ${formatBytes(file.size)}</p>`
          : `<p class="file-meta">PDF files only.</p>`}
      </div>
      <div class="sample-card">
        <div>
          <h3>Try a sample agreement</h3>
          <p>Explore how ContractIQ identifies important terms and the clauses that support them.</p>
        </div>
        <button class="btn secondary" id="upload-sample" data-busy>Use sample agreement</button>
      </div>
      <div id="upload-error">${state.uploadError ? `<div class="banner error">${escapeHtml(state.uploadError)}</div>` : ""}</div>
    </section>
  `;
  bindUpload();
}

function bindUpload() {
  const input = document.getElementById("file-input");
  const dropzone = document.getElementById("dropzone");
  document.getElementById("choose-file").addEventListener("click", () => input.click());
  document.getElementById("upload-file").addEventListener("click", uploadSelected);
  document.getElementById("upload-sample").addEventListener("click", runSample);
  input.addEventListener("change", () => selectFile(input.files[0]));
  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.click();
    }
  });
  ["dragenter", "dragover"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    const file = event.dataTransfer.files[0];
    selectFile(file);
  });
}

function selectFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
    state.selectedFile = null;
    state.uploadError = "Please choose a PDF. Other file types cannot be added.";
    renderUpload();
    return;
  }
  state.selectedFile = file;
  state.uploadError = "";
  renderUpload();
}

async function uploadSelected() {
  if (!state.selectedFile) return;
  const body = new FormData();
  body.append("file", state.selectedFile, state.selectedFile.name);
  await submitUpload("/showcase/documents", body);
}

async function runSample() {
  await submitUpload("/showcase/sample");
}

async function submitUpload(path, body) {
  setBusy(true);
  announce("Adding contract");
  try {
    const uploaded = await api(path, { method: "POST", body });
    state.selectedFile = null;
    announce(uploaded.duplicate ? "This contract is already in the workspace" : "Contract added");
    await startExtraction(uploaded.document_id);
  } catch (error) {
    setBusy(false);
    state.uploadError = error.message;
    if (route().name === "upload") renderUpload();
    else renderError(error);
  }
}

async function startExtraction(documentId) {
  setBusy(true);
  announce("Extracting terms");
  try {
    const job = await api(`/showcase/documents/${documentId}/extractions`, { method: "POST" });
    location.hash = `#/extractions/${job.extraction_id}`;
  } catch (error) {
    setBusy(false);
    renderError(error);
  }
}

function renderProgress(extraction, documentRecord) {
  setPage("Review", "Extracting terms");
  setNav("dashboard");
  const status = extraction.status;
  const steps = ["queued", "reserved", "running", "completed"];
  const currentIndex = steps.indexOf(status);
  main.innerHTML = `
    <section class="panel stack">
      <div class="field-head">
        <div>
          <p class="kicker">Contract</p>
          <h2>${escapeHtml(documentRecord ? documentRecord.filename : extraction.document_id)}</h2>
        </div>
        <span class="status ${escapeHtml(status)}">${escapeHtml(statusLabel(status))}</span>
      </div>
      <p class="muted">Status updates as the contract is processed.</p>
      <ol class="progress-list">
        ${steps.map((step, index) => {
          const current = step === status || (status === "completed" && index === steps.length - 1);
          const done = status === "failed" || status === "outcome_unknown"
            ? "—"
            : index <= currentIndex || status === "completed"
              ? "Done"
              : "Waiting";
          return `<li class="${current ? "current" : ""}"><span>${escapeHtml(statusLabel(step))}</span><span>${done}</span></li>`;
        }).join("")}
      </ol>
      ${status === "failed" ? `<div class="banner error">This extraction could not be finished${extraction.error_code ? ` (${escapeHtml(extraction.error_code)})` : ""}.</div>` : ""}
      ${status === "outcome_unknown" ? `<div class="banner warn">The outcome of this run is uncertain, so ContractIQ will not try it again.</div>` : ""}
      <div class="actions">
        <a class="btn secondary" href="#/">Back to workspace</a>
        ${status === "completed" ? `<a class="btn" href="#/results/${extraction.extraction_id}">Review findings</a>` : ""}
        ${status === "failed" ? `<button class="btn" data-busy id="retry-extract">Try a new extraction</button>` : ""}
      </div>
    </section>
  `;
  const retry = document.getElementById("retry-extract");
  if (retry) retry.addEventListener("click", () => startExtraction(extraction.document_id));
}

async function pollExtraction(extractionId, startedAt = Date.now()) {
  clearTimeout(state.pollTimer);
  try {
    const extraction = await api(`/showcase/extractions/${extractionId}`);
    const documentRecord = await api(`/showcase/documents/${extraction.document_id}`);
    renderProgress(extraction, documentRecord);
    setBusy(false);
    if (extraction.status === "completed") {
      location.hash = `#/results/${extractionId}`;
      return;
    }
    if (extraction.status === "failed" || extraction.status === "outcome_unknown") {
      announce(statusLabel(extraction.status));
      return;
    }
    if (Date.now() - startedAt > 180000) {
      renderError(new Error("This extraction is still running after three minutes. Return to the workspace and check it again."));
      return;
    }
    state.pollTimer = setTimeout(() => pollExtraction(extractionId, startedAt), 500);
  } catch (error) {
    setBusy(false);
    renderError(error);
  }
}

function existenceLabel(value) {
  if (value === "exact") return "Quote found";
  if (value === "whitespace_normalized" || value === "normalized") return "Quote found after normalization";
  if (value === "ambiguous") return "Quote appears more than once";
  if (value === "missing") return "Quote not found";
  return value;
}

function lexicalLabel(value) {
  if (value === "supported") return "Value appears in the quote";
  if (value === "not_supported") return "Value does not appear in the quote";
  if (value === "not_applicable") return "Lexical check not applicable";
  return value;
}

function semanticLabel(value) {
  if (value === "not_evaluated") return "Semantic support not evaluated";
  return `Semantic support: ${value}`;
}

function evidenceBlock(evidence) {
  const lexicalClass = evidence.lexical_support === "not_supported" ? "warn" : evidence.lexical_support === "supported" ? "ok" : "";
  const semanticClass = evidence.semantic_support === "not_evaluated" ? "unevaluated" : "";
  return `
    <blockquote class="quote">${escapeHtml(evidence.quote)}</blockquote>
    <div class="meta-row">
      <span class="pill">${escapeHtml(`Page ${evidence.page_number ?? "—"}`)}</span>
      <span class="pill ${evidence.existence === "missing" ? "warn" : evidence.existence === "ambiguous" ? "" : "ok"}">${escapeHtml(existenceLabel(evidence.existence))}</span>
      <span class="pill ${lexicalClass}">${escapeHtml(lexicalLabel(evidence.lexical_support))}</span>
      <span class="pill ${semanticClass}">${escapeHtml(semanticLabel(evidence.semantic_support))}</span>
    </div>
    ${evidence.lexical_support === "not_supported"
      ? `<p class="muted">The quote was found in the document, but the extracted value is not written in that passage.</p>`
      : ""}
  `;
}

function fieldSummary(field) {
  const evidence = (field.evidence && field.evidence[0]) || null;
  if (field.state === "absent") return "No supporting clause returned";
  if (evidence && evidence.lexical_support === "not_supported") return "Quote found, value not in quote";
  if (evidence) return existenceLabel(evidence.existence);
  return fieldStateLabel(field.state);
}

function fieldChipClass(field) {
  if (field.state === "absent") return "absent";
  if (field.state === "evidence_unsupported" || field.state === "extraction_failed") {
    return field.state;
  }
  const evidence = (field.evidence && field.evidence[0]) || null;
  if (evidence && evidence.lexical_support === "not_supported") return "warn";
  if (field.state === "present") return "present";
  return field.state || "";
}

function highlightValue(fields, fieldId) {
  const field = fields.find((item) => item.field_id === fieldId);
  if (!field || field.state === "absent") return "Not found";
  return formatValue(field.value);
}

function issueText(issue) {
  const base = ISSUE_COPY[issue.category] || issue.category;
  return issue.field_id ? `${issue.field_id}: ${base}` : base;
}

function renderResults(result, documentRecord) {
  setPage("Review", "Your contract is ready to review");
  setNav("dashboard");
  const fields = FIELD_ORDER.map((fieldId) => result.fields.find((field) => field.field_id === fieldId)).filter(Boolean);
  const issues = (result.issues || []).map((issue) => `<li>${escapeHtml(issueText(issue))}</li>`).join("");
  const runType = result.simulated ? "Demo run" : "Live model run";
  main.innerHTML = `
    <section class="review-head">
      <div>
        <p class="kicker">Contract</p>
        <h2>${escapeHtml(documentRecord.filename)}</h2>
        <p class="muted">Added ${formatWhen(documentRecord.created_at)}</p>
      </div>
      <a class="btn secondary" href="#/">Back to workspace</a>
    </section>
    <section class="facts">
      <div class="fact"><span class="kicker">Parties</span><strong>${escapeHtml(highlightValue(fields, "Parties"))}</strong></div>
      <div class="fact"><span class="kicker">Effective date</span><strong>${escapeHtml(highlightValue(fields, "Effective Date"))}</strong></div>
      <div class="fact"><span class="kicker">Governing law</span><strong>${escapeHtml(highlightValue(fields, "Governing Law"))}</strong></div>
      <div class="fact"><span class="kicker">Expiration</span><strong>${escapeHtml(highlightValue(fields, "Expiration Date"))}</strong></div>
    </section>
    ${issues ? `<section class="panel"><h2>Needs a closer look</h2><ul>${issues}</ul><p class="muted">A quote can be found in the document even when the extracted value is not written in that passage.</p></section>` : ""}
    <section class="stack" style="margin-top:20px">
      <h2>Extracted terms</h2>
      <div class="field-list">
        ${fields.map((field) => {
          const chip = fieldChipClass(field);
          const open = field.evidence && field.evidence.some((item) => item.lexical_support === "not_supported");
          return `
          <details class="field-card ${escapeHtml(chip)}" ${open ? "open" : ""}>
            <summary>
              <span class="field-name">${escapeHtml(field.field_id)}</span>
              <span class="field-value">${escapeHtml(field.state === "absent" ? "Not found" : formatValue(field.value))}</span>
              <span class="status ${escapeHtml(chip)}">${escapeHtml(fieldSummary(field))}</span>
            </summary>
            <div class="field-body">
              <div>
                <p class="kicker">Extracted value</p>
                <p class="value">${escapeHtml(field.state === "absent" ? "Not found" : formatValue(field.value))}</p>
              </div>
              ${field.evidence && field.evidence.length
                ? field.evidence.map((item) => `<div><p class="kicker">In the document</p>${evidenceBlock(item)}</div>`).join("")
                : `<p class="muted">No evidence quote was returned for this term.</p>`}
              ${field.failure_detail ? `<div class="banner warn">${escapeHtml(field.failure_detail)}</div>` : ""}
            </div>
          </details>
        `;
        }).join("")}
      </div>
    </section>
    <details class="run-details">
      <summary>Run details</summary>
      <div class="detail-grid">
        <p><span class="kicker">Run type</span><br>${escapeHtml(runType)}</p>
        <p><span class="kicker">Provider</span><br>${escapeHtml(result.provider_label || "—")}</p>
        <p><span class="kicker">Requested model</span><br>${escapeHtml(result.requested_model)}</p>
        <p><span class="kicker">Actual model</span><br>${escapeHtml(result.actual_model || "—")}</p>
        <p><span class="kicker">Parser</span><br>${escapeHtml(result.parser_name)} ${escapeHtml(result.parser_version)}</p>
        <p><span class="kicker">Schema</span><br>${escapeHtml(result.schema_version)}</p>
      </div>
    </details>
    <div class="actions">
      <a class="btn" href="#/upload">Add another contract</a>
      <a class="btn secondary" href="#/">Workspace</a>
    </div>
  `;
}

async function renderResultsRoute(extractionId) {
  const result = await api(`/showcase/extractions/${extractionId}/result`);
  const documentRecord = await api(`/showcase/documents/${result.document_id}`);
  renderResults(result, documentRecord);
}

async function render() {
  clearTimeout(state.pollTimer);
  const current = route();
  try {
    if (!state.session) await loadSession();
    if (current.name === "dashboard") {
      await loadDocuments();
      renderDashboard();
      return;
    }
    if (current.name === "upload") {
      renderUpload();
      return;
    }
    if (current.name === "progress") {
      await pollExtraction(current.extractionId);
      return;
    }
    if (current.name === "results") {
      await renderResultsRoute(current.extractionId);
    }
  } catch (error) {
    sessionStatus.textContent = "Workspace unavailable";
    renderError(error);
  }
}

window.addEventListener("hashchange", render);
window.addEventListener("DOMContentLoaded", render);
