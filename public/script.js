(() => {
  "use strict";

  const emptyAnalysis = () => ({
    confirmed: [], unclear: [], missing: [], questions: [],
    brief: { title: "", overview: "", scope: "", requirements: "", timeline: "", assumptions: "", pending_information: "" },
    checklist: [],
  });
  const requestInput = document.querySelector("#request-input");
  const characterCount = document.querySelector("#character-count");
  const analyzeButton = document.querySelector("#analyze-button");
  const clearInputButton = document.querySelector("#clear-input");
  const useExampleButton = document.querySelector("#use-example");
  const retryButton = document.querySelector("#retry-analysis");
  const inputShell = document.querySelector(".request-input-shell");
  const inputFeedback = document.querySelector("#input-status");
  const feedbackMessage = document.querySelector(".feedback-message");
  const toast = document.querySelector("#toast");
  const maxRequestLength = Number(requestInput.getAttribute("maxlength")) || 2000;
  const exampleRequest = "We need a fresh website for Northstar Coffee. It should feel premium but warm, help people find our locations, and make ordering beans online feel effortless. Ideally, we’d launch before our summer menu in about six weeks.";
  const configuredApiUrl = String(window.BRIEFREADY_API_URL || document.documentElement.dataset.apiUrl || "").replace(/\/$/, "");
  const isLocalFrontend = ["localhost", "127.0.0.1"].includes(window.location.hostname) && window.location.port === "5500";
  const analyzeEndpoint = `${configuredApiUrl || (isLocalFrontend ? "http://127.0.0.1:5000" : "")}/api/analyze`;
  const briefFieldIds = { title: "#project-title", overview: "#brief-overview", scope: "#brief-scope", requirements: "#brief-requirements", timeline: "#brief-timeline", assumptions: "#brief-assumptions", pending_information: "#brief-pending" };
  let activeAnalysis = emptyAnalysis();
  let toastTimer;
  let lastRequest = "";

  const showToast = (message) => { toast.textContent = message; toast.classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.classList.remove("show"), 2800); };
  const copyText = async (value, message) => {
    try { await navigator.clipboard.writeText(value); } catch {
      const helper = document.createElement("textarea"); helper.value = value; helper.setAttribute("readonly", ""); helper.style.position = "fixed"; helper.style.opacity = "0"; document.body.appendChild(helper); helper.select(); document.execCommand("copy"); helper.remove();
    }
    showToast(message);
  };
  const node = (tag, className, value) => { const item = document.createElement(tag); if (className) item.className = className; if (value !== undefined) item.append(document.createTextNode(String(value ?? ""))); return item; };
  const updateCharacterCount = () => { const count = requestInput.value.length; characterCount.textContent = `${count.toLocaleString()} / ${maxRequestLength.toLocaleString()}`; clearInputButton.disabled = count === 0; };
  const setInputFeedback = (message = "", type = "error", canRetry = false) => { feedbackMessage.textContent = message; inputFeedback.classList.toggle("has-message", Boolean(message)); inputFeedback.classList.toggle("success", type === "success"); inputShell.classList.toggle("has-error", Boolean(message) && type === "error"); inputShell.classList.toggle("has-success", Boolean(message) && type === "success"); retryButton.hidden = !canRetry; };
  const validateRequest = () => {
    if (!requestInput.value.trim()) { setInputFeedback("Add a client request before analyzing."); requestInput.focus(); return false; }
    if (requestInput.value.length > maxRequestLength) { setInputFeedback(`Your request is too long. Keep it under ${maxRequestLength.toLocaleString()} characters.`); requestInput.focus(); return false; }
    return true;
  };
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const isString = (value) => typeof value === "string" && value.trim().length > 0;
  const validateApiAnalysis = (analysis) => {
    const fields = ["confirmed", "unclear", "missing", "questions", "brief", "checklist"];
    if (!isObject(analysis) || fields.some((field) => !(field in analysis)) || fields.some((field) => field !== "brief" && !Array.isArray(analysis[field])) || !isObject(analysis.brief)) throw new Error("The API returned an incomplete analysis.");
    analysis.confirmed.forEach((item) => { if (!isObject(item) || !isString(item.title) || !isString(item.source_phrase) || item.status !== "Verified") throw new Error("The API returned an invalid confirmed requirement."); });
    analysis.unclear.forEach((item) => { if (!isObject(item) || !isString(item.phrase) || !isString(item.explanation) || !isString(item.clarification_required)) throw new Error("The API returned an invalid unclear requirement."); });
    analysis.missing.forEach((item) => { if (!isObject(item) || !isString(item.field) || !isString(item.importance) || item.status !== "To be confirmed") throw new Error("The API returned invalid missing information."); });
    analysis.questions.forEach((item) => { if (!isObject(item) || !isString(item.question) || !["High", "Medium", "Low"].includes(item.priority)) throw new Error("The API returned an invalid question priority."); });
    ["title", "overview", "scope", "requirements", "timeline", "assumptions", "pending_information"].forEach((field) => { if (!isString(analysis.brief[field])) throw new Error("The API returned an incomplete project brief."); });
    analysis.checklist.forEach((item) => { if (!isObject(item) || !isString(item.label)) throw new Error("The API returned an invalid checklist."); });
    return { ...analysis, checklist: analysis.checklist.map((item) => ({ label: item.label, complete: false })) };
  };
  const emptyState = (container, message) => container.append(node("p", "empty-state", message));
  const updateDeliverableProgress = () => { const total = activeAnalysis.checklist.length; const complete = activeAnalysis.checklist.filter((item) => item.complete).length; document.querySelector("#deliverables-count").textContent = `${complete} / ${total}`; document.querySelector("#deliverables-progress").style.width = `${total ? complete / total * 100 : 0}%`; };
  const bindChecklist = () => document.querySelectorAll("[data-deliverable-index]").forEach((checkbox) => checkbox.addEventListener("change", () => { activeAnalysis.checklist[Number(checkbox.dataset.deliverableIndex)].complete = checkbox.checked; checkbox.closest(".check-item").classList.toggle("checked", checkbox.checked); updateDeliverableProgress(); }));

  const renderAnalysis = (analysis = activeAnalysis) => {
    activeAnalysis = analysis;
    document.querySelector("#confirmed-count").textContent = analysis.confirmed.length;
    document.querySelector("#unclear-count").textContent = analysis.unclear.length;
    document.querySelector("#missing-count").textContent = analysis.missing.length;
    const confirmedList = document.querySelector("#confirmed-list"); const unclearList = document.querySelector("#unclear-list"); const missingList = document.querySelector("#missing-list"); const questionsList = document.querySelector("#questions-list"); const checklist = document.querySelector("#checklist");
    [confirmedList, unclearList, missingList, questionsList, checklist].forEach((item) => item.replaceChildren());
    if (!analysis.confirmed.length) emptyState(confirmedList, "Confirmed requirements will appear after analysis.");
    analysis.confirmed.forEach((item) => { const card = node("div", "requirement-item"); const top = node("div", "requirement-top"); top.append(node("strong", "", item.title), node("span", "verified-status", `✓ ${item.status}`)); card.append(top, node("span", "source-label", "Source phrase"), node("div", "source-phrase", `“${item.source_phrase}”`)); confirmedList.append(card); });
    if (!analysis.unclear.length) emptyState(unclearList, "No unclear requirements were identified.");
    analysis.unclear.forEach((item) => { const card = node("div", "requirement-item"); const top = node("div", "requirement-top"); top.append(node("strong", "", item.phrase), node("span", "verified-status unclear-status", "Needs clarity")); const explanation = node("p", "requirement-explanation"); explanation.append(node("span", "why-label", "Why clarification is required"), document.createTextNode(`${item.explanation} ${item.clarification_required}`)); card.append(top, node("span", "source-label", "Original phrase"), node("div", "source-phrase", `“${item.phrase}”`), explanation); unclearList.append(card); });
    if (!analysis.missing.length) emptyState(missingList, "No missing information was identified."); else { const grid = node("div", "missing-grid"); analysis.missing.forEach((item) => { const card = node("div", "missing-item"); const meta = node("div", "missing-meta"); meta.append(node("span", "pending-status", item.status), node("span", `importance ${item.importance.toLowerCase()}`, `${item.importance} importance`)); card.append(node("strong", "", item.field), meta); grid.append(card); }); missingList.append(grid); }
    if (!analysis.questions.length) emptyState(questionsList, "No clarification questions are needed yet.");
    analysis.questions.forEach((item, index) => { const card = node("article", "question-card"); const content = node("div", "question-content"); const meta = node("div", "question-meta"); meta.append(node("span", "", "Clarification"), node("span", `priority-badge priority-${item.priority.toLowerCase()}`, `${item.priority} priority`)); const title = node("h3", "", item.question); const label = node("label", "sr-only", item.question); label.htmlFor = `question-${index}`; const answer = document.createElement("input"); answer.id = `question-${index}`; answer.className = "answer-input"; answer.dataset.questionIndex = index; answer.placeholder = "Add an answer or leave for later"; content.append(meta, title, label, answer); card.append(node("div", "question-number", String(index + 1).padStart(2, "0")), content); questionsList.append(card); });
    if (!analysis.checklist.length) emptyState(checklist, "Deliverables will appear after analysis.");
    analysis.checklist.forEach((item, index) => { const label = node("label", `check-item${item.complete ? " checked" : ""}`); const checkbox = document.createElement("input"); checkbox.type = "checkbox"; checkbox.dataset.deliverableIndex = index; checkbox.checked = item.complete; label.append(checkbox, node("span", "custom-check", "✓"), node("span", "", item.label)); checklist.append(label); });
    bindChecklist(); updateDeliverableProgress(); document.querySelector("#results-summary").textContent = `${analysis.confirmed.length + analysis.unclear.length + analysis.missing.length} signals · ${analysis.questions.length} priority questions`;
  };
  const setBriefFields = (brief) => Object.entries(brief).forEach(([key, value]) => { const field = document.querySelector(briefFieldIds[key]); if (field) field.value = value; });
  const briefText = () => Object.entries(briefFieldIds).map(([key, selector]) => `${key}: ${document.querySelector(selector).value}`).join("\n\n");

  const analyzeRequest = async () => {
    if (analyzeButton.disabled || !validateRequest()) return;
    lastRequest = requestInput.value; analyzeButton.disabled = true; analyzeButton.classList.add("is-loading"); analyzeButton.setAttribute("aria-busy", "true"); retryButton.hidden = true; setInputFeedback();
    try {
      const response = await fetch(analyzeEndpoint, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ message: lastRequest }) });
      let payload; try { payload = await response.json(); } catch { throw new Error("The server returned an invalid response."); }
      if (!response.ok || !payload.success) throw new Error(payload.message || `Analysis failed with status ${response.status}.`);
      const analysis = validateApiAnalysis(payload.data); renderAnalysis(analysis); setBriefFields(analysis.brief); setInputFeedback("Analysis complete. Review the extracted requirements below.", "success"); document.querySelector("#analysis-results").scrollIntoView({ behavior: "smooth", block: "start" }); showToast("Your clarity snapshot is ready");
    } catch (error) { setInputFeedback(`${error.message || "We could not analyze this request."} Your request is still here.`, "error", true); }
    finally { analyzeButton.disabled = false; analyzeButton.classList.remove("is-loading"); analyzeButton.removeAttribute("aria-busy"); }
  };
  requestInput.addEventListener("input", () => { updateCharacterCount(); if (inputFeedback.textContent) setInputFeedback(); });
  clearInputButton.addEventListener("click", () => { requestInput.value = ""; updateCharacterCount(); setInputFeedback(); requestInput.focus(); });
  useExampleButton.addEventListener("click", () => { requestInput.value = exampleRequest; updateCharacterCount(); setInputFeedback("Example request added. Make it your own before analyzing.", "success"); requestInput.focus(); });
  retryButton.addEventListener("click", () => { requestInput.value = lastRequest || requestInput.value; analyzeRequest(); });
  analyzeButton.addEventListener("click", analyzeRequest);
  requestInput.addEventListener("keydown", (event) => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); analyzeRequest(); } });
  document.querySelectorAll("[data-scroll-to]").forEach((button) => button.addEventListener("click", () => document.getElementById(button.dataset.scrollTo)?.scrollIntoView({ behavior: "smooth", block: "start" })));
  document.querySelectorAll("[data-copy-section]").forEach((button) => button.addEventListener("click", () => { const section = document.querySelector(`#${button.dataset.copySection}`); copyText(section.innerText, `${button.dataset.copySection === "questions" ? "Questions" : "Analysis"} copied to your clipboard`); }));
  document.querySelectorAll("[data-copy-panel]").forEach((button) => button.addEventListener("click", () => { const panel = document.querySelector(`#${button.dataset.copyPanel}`); copyText(panel.innerText, "Section copied to your clipboard"); }));
  document.querySelector("#save-answers").addEventListener("click", () => { activeAnalysis.questions.forEach((item, index) => { const field = document.querySelector(`#question-${index}`); if (field) item.answer = field.value.trim(); }); showToast("Answers saved to your brief"); });
  document.querySelector("#copy-brief").addEventListener("click", () => copyText(briefText(), "Full project brief copied to your clipboard"));
  document.querySelector("#share-brief").addEventListener("click", () => showToast("Share link preview created"));
  document.querySelector("#add-deliverable").addEventListener("click", () => showToast("Add deliverable flow is ready for your next scope decision"));
  document.querySelector("#reset-analysis").addEventListener("click", () => { activeAnalysis = emptyAnalysis(); renderAnalysis(activeAnalysis); setBriefFields(activeAnalysis.brief); requestInput.value = ""; updateCharacterCount(); setInputFeedback(); document.querySelector("#brief-editor").classList.add("reset-highlight"); setTimeout(() => document.querySelector("#brief-editor").classList.remove("reset-highlight"), 850); showToast("Analysis reset"); });
  updateCharacterCount(); setBriefFields(activeAnalysis.brief); renderAnalysis(activeAnalysis);
})();
