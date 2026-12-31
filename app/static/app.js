const state = {
  model: null,
  version: null,
  pollTimer: null,
};

const $ = (id) => document.getElementById(id);

function actor() {
  return $("actorInput").value.trim() || "访客";
}

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 2600);
}

async function api(path, options = {}) {
  const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || data.message || "请求失败");
  }
  return data;
}

function setTab(name) {
  document.querySelectorAll(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${name}`));
}

function statusClass(value) {
  return `status-${value || ""}`;
}

async function loadMeta() {
  const meta = await api("/api/meta");
  $("modelerBadge").textContent = meta.modeler.llm_enabled ? "已接入大模型" : "演示建模器（未配置 LLM）";
  $("demoList").innerHTML = meta.demos.map((demo) => `
    <div class="demo-item">
      <div>
        <strong>${demo.name}</strong>
        <p class="hint">${demo.summary}</p>
      </div>
      <button data-demo="${demo.id}">加载</button>
    </div>
  `).join("");
  $("demoList").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => loadDemo(button.dataset.demo, meta.demos.find((item) => item.id === button.dataset.demo)));
  });
}

async function loadDemo(demoId, demo) {
  if (demo && demo.example_prompt) $("problemText").value = demo.example_prompt;
  const data = await api("/api/models/from-demo", {
    method: "POST",
    body: JSON.stringify({ demo_id: demoId, actor: actor() }),
  });
  applyModel(data.model);
  toast("演示模型已生成，请审阅后批准求解");
}

async function createFromText() {
  const text = $("problemText").value.trim();
  if (!text) {
    toast("请先输入业务问题");
    return;
  }
  const data = await api("/api/models/from-text", {
    method: "POST",
    body: JSON.stringify({ text, actor: actor() }),
  });
  applyModel(data.model);
  toast("模型已生成，请完成人工审阅");
}

function applyModel(model) {
  state.model = model;
  state.version = model.latest;
  renderModel();
}

function currentVersion() {
  return state.version;
}

function renderModel() {
  const version = currentVersion();
  if (!state.model || !version) {
    $("modelEmpty").classList.remove("hidden");
    $("modelView").classList.add("hidden");
    return;
  }
  $("modelEmpty").classList.add("hidden");
  $("modelView").classList.remove("hidden");
  $("modelName").textContent = state.model.name;
  $("modelVersion").textContent = `v${version.version}`;
  $("modelSource").textContent = version.source;
  $("modelValidation").textContent = version.validation_status;
  $("modelValidation").className = statusClass(version.validation_status);
  $("modelReview").textContent = version.review_status;
  $("modelReview").className = statusClass(version.review_status);
  $("modelNotes").innerHTML = (version.notes || []).map((note) => `<li>${note}</li>`).join("");
  $("irEditor").value = JSON.stringify(version.ir, null, 2);
  renderIrTables(version.ir);
  $("btnApprove").disabled = version.validation_status !== "valid";
  $("btnSolve").disabled = version.review_status !== "approved";
}

function renderIrTables(ir) {
  const variables = ir.variables || [];
  $("varTable").innerHTML = table(
    ["名称", "类型", "说明"],
    variables.slice(0, 80).map((item) => [item.name, item.kind, item.description || ""])
  ) + (variables.length > 80 ? `<p class="hint">仅展示前 80 个变量，完整内容见 JSON。</p>` : "");

  const constraints = ir.constraints || [];
  $("constraintTable").innerHTML = table(
    ["编号", "类型", "说明"],
    constraints.slice(0, 80).map((item) => [item.id, item.kind, item.description || ""])
  ) + (constraints.length > 80 ? `<p class="hint">仅展示前 80 条约束，完整内容见 JSON。</p>` : "");

  const objective = (ir.objectives || [])[0];
  $("objectiveBox").textContent = objective
    ? `${objective.sense === "minimize" ? "最小化" : "最大化"}：${objective.description || "线性目标"}`
    : "无目标函数，按可行性求解。";
}

function table(headers, rows) {
  return `<table><thead><tr>${headers.map((item) => `<th>${item}</th>`).join("")}</tr></thead><tbody>${
    rows.map((row) => `<tr>${row.map((cell) => `<td>${cell ?? ""}</td>`).join("")}</tr>`).join("")
  }</tbody></table>`;
}

async function refreshCurrent() {
  if (!state.model) return;
  const model = await api(`/api/models/${state.model.id}`);
  applyModel(model);
}

async function validateCurrent() {
  const version = currentVersion();
  await api(`/api/models/${state.model.id}/versions/${version.version}/validate`, {
    method: "POST",
    body: JSON.stringify({ actor: actor() }),
  });
  await refreshCurrent();
  toast("校验完成");
}

async function reviewCurrent(decision) {
  const version = currentVersion();
  await api(`/api/models/${state.model.id}/versions/${version.version}/review`, {
    method: "POST",
    body: JSON.stringify({ decision, actor: actor(), comment: decision === "approved" ? "人工确认可求解" : "人工驳回" }),
  });
  await refreshCurrent();
  toast(decision === "approved" ? "已批准，可以提交求解" : "已驳回");
}

async function saveIr() {
  let ir;
  try {
    ir = JSON.parse($("irEditor").value);
  } catch (error) {
    toast("JSON 无法解析");
    return;
  }
  const version = await api(`/api/models/${state.model.id}/versions`, {
    method: "POST",
    body: JSON.stringify({ ir, actor: actor() }),
  });
  await refreshCurrent();
  toast(`已保存为 v${version.version}，请重新审阅`);
}

async function solveCurrent() {
  const version = currentVersion();
  const job = await api(`/api/models/${state.model.id}/versions/${version.version}/solve`, {
    method: "POST",
    body: JSON.stringify({ actor: actor(), time_limit_seconds: Number($("timeLimit").value || 10) }),
  });
  toast(`任务 ${job.id} 已入队`);
  setTab("jobs");
  $("resultView").classList.add("hidden");
  $("resultEmpty").classList.remove("hidden");
  $("resultEmpty").textContent = `任务 ${job.id} 已入队，正在求解…`;
  await refreshJobs();
  pollJob(job.id);
}

async function refreshJobs() {
  const data = await api("/api/jobs");
  $("jobTable").innerHTML = table(
    ["任务", "模型", "状态", "提交人", "操作"],
    data.items.map((job) => [
      job.id,
      `${job.model_id} / v${job.version}`,
      `<span class="${statusClass(job.status)}">${job.status}</span>`,
      job.created_by,
      `<button data-job="${job.id}">查看</button>`,
    ])
  );
  $("jobTable").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => showJob(button.dataset.job));
  });
}

async function showJob(jobId) {
  const job = await api(`/api/jobs/${jobId}`);
  if (!job.result && ["queued", "running"].includes(job.status)) {
    $("resultEmpty").classList.remove("hidden");
    $("resultView").classList.add("hidden");
    $("resultEmpty").textContent = `任务 ${job.id} 当前状态：${job.status}`;
    return;
  }
  $("resultEmpty").classList.add("hidden");
  $("resultView").classList.remove("hidden");
  const result = job.result || {};
  $("resultJob").textContent = job.id;
  $("resultStatus").textContent = `${job.status} / ${result.status || ""}`;
  $("resultObjective").textContent = result.objective ?? "—";
  $("resultTime").textContent = result.wall_time_seconds != null ? `${result.wall_time_seconds.toFixed(3)} 秒` : "—";
  $("resultMessage").textContent = result.message || job.error || "";
  const hints = result.infeasibility_hints || [];
  $("hintBox").innerHTML = hints.length
    ? `<h4>不可行提示</h4><ul>${hints.map((hint) => `<li>${hint.constraint_id || ""} ${hint.description || ""}</li>`).join("")}</ul>`
    : "";
  renderBusinessResult(job, result);
  const assignments = Object.entries(result.assignments || {});
  $("assignmentTable").innerHTML = table(
    ["变量", "取值"],
    assignments.slice(0, 200).map(([name, value]) => [name, value])
  );
}

function renderBusinessResult(job, result) {
  const assignments = result.assignments || {};
  const box = $("businessResult");
  if (!Object.keys(assignments).length) {
    box.innerHTML = `<p class="hint">暂无赋值结果。</p>`;
    return;
  }
  const rosterKeys = Object.keys(assignments).filter((name) => /^n\d+_d\d+_/.test(name) && assignments[name] === 1);
  if (rosterKeys.length) {
    const days = Math.max(...rosterKeys.map((name) => Number(name.split("_")[1].slice(1)))) + 1;
    const nurses = Math.max(...rosterKeys.map((name) => Number(name.split("_")[0].slice(1)))) + 1;
    const labels = { early: "早", late: "中", night: "夜", off: "休" };
    let html = `<div class="roster"><div class="roster-row"><div></div>${Array.from({ length: days }, (_, day) => `<div class="cell">D${day + 1}</div>`).join("")}</div>`;
    for (let nurse = 0; nurse < nurses; nurse += 1) {
      html += `<div class="roster-row"><div>护士${nurse + 1}</div>`;
      for (let day = 0; day < days; day += 1) {
        const shift = ["early", "late", "night", "off"].find((item) => assignments[`n${nurse}_d${day}_${item}`] === 1) || "off";
        html += `<div class="cell ${shift === "off" ? "off" : ""}">${labels[shift]}</div>`;
      }
      html += `</div>`;
    }
    html += `</div>`;
    box.innerHTML = html;
    return;
  }
  const assigned = Object.keys(assignments).filter((name) => name.startsWith("x_w") && assignments[name] === 1);
  if (assigned.length) {
    const workers = ["陈晨", "刘洋", "王敏", "赵磊", "孙悦"];
    const tasks = ["接口联调", "数据清洗", "值班支持", "模型评估", "文档复核"];
    box.innerHTML = `<ul>${assigned.map((name) => {
      const match = name.match(/^x_w(\d+)_t(\d+)$/);
      if (!match) return `<li>${name}</li>`;
      const worker = workers[Number(match[1])] || `成员${Number(match[1]) + 1}`;
      const task = tasks[Number(match[2])] || `任务${Number(match[2]) + 1}`;
      return `<li>${worker} → ${task}</li>`;
    }).join("")}</ul>`;
    return;
  }
  box.innerHTML = `<p class="hint">已返回全部变量赋值，可在下表核对。</p>`;
}

function pollJob(jobId) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    const job = await api(`/api/jobs/${jobId}`);
    await refreshJobs();
    if (!["queued", "running"].includes(job.status)) {
      clearInterval(state.pollTimer);
      await showJob(jobId);
      toast(`任务完成：${job.status}`);
    } else {
      $("resultEmpty").textContent = `任务 ${job.id} 当前状态：${job.status}`;
    }
  }, 600);
}

async function refreshGovernance() {
  const models = await api("/api/models");
  $("govModels").innerHTML = table(
    ["模型", "最新版本", "校验", "审阅", "创建人"],
    models.items.map((model) => [
      model.name,
      `v${model.latest_version}`,
      model.latest ? model.latest.validation_status : "",
      model.latest ? model.latest.review_status : "",
      model.created_by,
    ])
  );
  const audit = await api("/api/audit");
  $("auditTable").innerHTML = table(
    ["时间", "操作人", "动作", "对象"],
    audit.items.map((item) => [item.at, item.actor, item.action, `${item.entity_type}:${item.entity_id}`])
  );
}

async function refreshWebhooks() {
  const data = await api("/api/webhooks");
  $("webhookTable").innerHTML = table(
    ["编号", "地址", "登记人"],
    data.items.map((item) => [item.id, item.url, item.created_by])
  );
}

async function registerWebhook() {
  const url = $("webhookUrl").value.trim();
  await api("/api/webhooks", { method: "POST", body: JSON.stringify({ url, actor: actor() }) });
  $("webhookUrl").value = "";
  await refreshWebhooks();
  toast("Webhook 已登记");
}

function bind() {
  document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
    setTab(tab.dataset.tab);
    if (tab.dataset.tab === "jobs") refreshJobs();
    if (tab.dataset.tab === "governance") refreshGovernance();
    if (tab.dataset.tab === "integrate") refreshWebhooks();
  }));
  $("btnFromText").addEventListener("click", () => createFromText().catch((error) => toast(error.message)));
  $("btnValidate").addEventListener("click", () => validateCurrent().catch((error) => toast(error.message)));
  $("btnApprove").addEventListener("click", () => reviewCurrent("approved").catch((error) => toast(error.message)));
  $("btnReject").addEventListener("click", () => reviewCurrent("rejected").catch((error) => toast(error.message)));
  $("btnSolve").addEventListener("click", () => solveCurrent().catch((error) => toast(error.message)));
  $("btnSaveIr").addEventListener("click", () => saveIr().catch((error) => toast(error.message)));
  $("btnRefreshJobs").addEventListener("click", () => refreshJobs().catch((error) => toast(error.message)));
  $("btnRefreshModels").addEventListener("click", () => refreshGovernance().catch((error) => toast(error.message)));
  $("btnRefreshAudit").addEventListener("click", () => refreshGovernance().catch((error) => toast(error.message)));
  $("btnRegisterWebhook").addEventListener("click", () => registerWebhook().catch((error) => toast(error.message)));
}

bind();
loadMeta().catch((error) => toast(error.message));
