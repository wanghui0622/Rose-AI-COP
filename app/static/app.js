const state = {
  model: null,
  version: null,
  pollTimer: null,
  lastJob: null,
};

const LABELS = {
  source: { demo: "演示场景", fallback: "演示建模", demo_llm: "LangChain 演示模型", llm: "大模型", manual: "手工修订" },
  validation: { valid: "已通过", invalid: "未通过", pending: "待检查" },
  review: { pending_review: "待确认", approved: "已批准", rejected: "已驳回" },
  job: { queued: "排队中", running: "求解中", succeeded: "已完成", failed: "失败", infeasible: "无可行解" },
  solver: { OPTIMAL: "最优解", FEASIBLE: "可行解", INFEASIBLE: "无可行解", MODEL_INVALID: "模型无效", UNKNOWN: "未完成" },
  kind: {
    bool: "是否选择",
    int: "整数",
    interval: "时间段",
    linear: "数量关系",
    all_different: "互不相同",
    exactly_one: "恰好选一个",
    at_most_one: "最多选一个",
    at_least_one: "至少选一个",
    implication: "如果…那么…",
    equality: "等于",
    no_overlap: "时间不重叠",
    cumulative: "资源容量",
    element: "按下标取值",
    table: "允许组合",
    max_equality: "取最大值",
    min_equality: "取最小值",
    abs_equality: "绝对值",
  },
  action: {
    "model.create": "创建模型",
    "model.version.create": "保存新版本",
    "model.validate": "检查模型",
    "model.review": "确认模型",
    "job.enqueue": "提交求解",
    "job.complete": "求解完成",
    "job.fail": "求解失败",
    "webhook.register": "登记回调",
  },
};

const $ = (id) => document.getElementById(id);

function actor() {
  return $("actorInput").value.trim() || "访客";
}

function label(group, value) {
  return (LABELS[group] && LABELS[group][value]) || value || "—";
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

function currentStep() {
  const version = currentVersion();
  if (state.lastJob && state.lastJob.result) return 4;
  if (version && version.review_status === "approved") return 3;
  if (version) return 2;
  return 1;
}

function updateGuide() {
  const step = currentStep();
  document.querySelectorAll(".step").forEach((item) => {
    const value = Number(item.dataset.step);
    item.classList.toggle("active", value === step);
    item.classList.toggle("done", value < step);
  });
  const texts = {
    1: "选择一个演示场景，或用自己的话描述问题，然后生成模型。",
    2: "请核对平台抽出的规则。确认无误后点击“确认无误，批准求解”。",
    3: "模型已批准。点击“开始求解”，等待计算完成。",
    4: "先看建议方案。需要核对细节时，再展开技术明细。",
  };
  $("nextStepText").textContent = texts[step];
}

async function loadMeta() {
  const meta = await api("/api/meta");
  $("modelerBadge").textContent = meta.modeler.llm_enabled ? "LangChain 已接入大模型" : "LangChain 演示模型";
  $("demoList").innerHTML = meta.demos.map((demo) => `
    <div class="demo-item">
      <div>
        <strong>${demo.name}</strong>
        <p class="hint">${demo.summary}</p>
      </div>
      <button class="primary" data-demo="${demo.id}">用这个场景开始</button>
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
  state.lastJob = null;
  applyModel(data.model);
  $("stepReview").scrollIntoView({ behavior: "smooth", block: "start" });
  toast("模型已生成，请先确认规则");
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
  state.lastJob = null;
  applyModel(data.model);
  $("stepReview").scrollIntoView({ behavior: "smooth", block: "start" });
  toast("模型已生成，请先确认规则");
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
    $("btnSolve").disabled = true;
    $("solveHint").textContent = "请先完成第 2 步的模型确认。";
    updateGuide();
    return;
  }
  $("modelEmpty").classList.add("hidden");
  $("modelView").classList.remove("hidden");
  $("modelName").textContent = state.model.name;
  $("modelVersion").textContent = `第 ${version.version} 版`;
  $("modelSource").textContent = label("source", version.source);
  $("modelValidation").textContent = label("validation", version.validation_status);
  $("modelValidation").className = statusClass(version.validation_status);
  $("modelReview").textContent = label("review", version.review_status);
  $("modelReview").className = statusClass(version.review_status);
  $("modelNotes").innerHTML = (version.notes || []).map((note) => `<li>${note}</li>`).join("");
  $("irEditor").value = JSON.stringify(version.ir, null, 2);
  renderIrTables(version.ir);
  $("btnApprove").disabled = version.validation_status !== "valid" || version.review_status === "approved";
  $("btnApprove").textContent = version.review_status === "approved" ? "已批准" : "确认无误，批准求解";
  $("btnSolve").disabled = version.review_status !== "approved";
  $("solveHint").textContent = version.review_status === "approved"
    ? "模型已批准，可以开始求解。"
    : "请先完成第 2 步的模型确认。";
  $("reviewPrompt").textContent = version.review_status === "approved"
    ? "这份模型已经批准。如需改规则，请先保存修改并重新确认。"
    : "请核对上面的规则。确认无误后批准，平台才会求解。";
  updateGuide();
}

function renderIrTables(ir) {
  const variables = ir.variables || [];
  const constraints = ir.constraints || [];
  const meta = ir.metadata || {};
  if (meta.scenario === "nurse_rostering") {
    $("decisionSummary").textContent = `为 ${meta.nurses} 名护士安排 ${meta.days} 天班次。每天每人只能上早班、中班、夜班或休息中的一种。`;
  } else if (meta.scenario === "task_assignment") {
    $("decisionSummary").textContent = `把 ${ (meta.tasks || []).length } 项任务分给 ${ (meta.workers || []).length } 名成员，每人一项、每项一人。`;
  } else {
    $("decisionSummary").textContent = `共有 ${variables.length} 个决策变量、${constraints.length} 条规则。`;
  }

  $("varTable").innerHTML = table(
    ["含义", "类型"],
    variables.slice(0, 40).map((item) => [item.description || item.name, label("kind", item.kind)])
  ) + (variables.length > 40 ? `<p class="hint">仅展示前 40 项，完整列表见高级 JSON。</p>` : "");

  $("constraintTable").innerHTML = table(
    ["规则说明", "类型"],
    constraints.map((item) => [item.description || item.id, label("kind", item.kind)])
  );

  const objective = (ir.objectives || [])[0];
  $("objectiveBox").textContent = objective
    ? `${objective.sense === "minimize" ? "尽量降低" : "尽量提高"}：${objective.description || "线性目标"}`
    : "没有优化目标，只寻找满足全部规则的可行方案。";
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
  toast("模型检查完成");
}

async function reviewCurrent(decision) {
  const version = currentVersion();
  await api(`/api/models/${state.model.id}/versions/${version.version}/review`, {
    method: "POST",
    body: JSON.stringify({ decision, actor: actor(), comment: decision === "approved" ? "人工确认可求解" : "人工驳回" }),
  });
  await refreshCurrent();
  if (decision === "approved") {
    $("stepSolve").scrollIntoView({ behavior: "smooth", block: "start" });
    toast("已批准，可以开始求解");
  } else {
    toast("已驳回，请修改后再确认");
  }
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
  state.lastJob = null;
  await refreshCurrent();
  toast(`已保存为第 ${version.version} 版，请重新确认`);
}

async function solveCurrent() {
  const version = currentVersion();
  const job = await api(`/api/models/${state.model.id}/versions/${version.version}/solve`, {
    method: "POST",
    body: JSON.stringify({ actor: actor(), time_limit_seconds: Number($("timeLimit").value || 10) }),
  });
  toast("已开始求解");
  $("resultView").classList.add("hidden");
  $("resultEmpty").classList.remove("hidden");
  $("resultEmpty").textContent = "正在求解，请稍候…";
  $("stepResult").scrollIntoView({ behavior: "smooth", block: "start" });
  pollJob(job.id);
}

async function refreshJobs() {
  const data = await api("/api/jobs");
  $("jobTable").innerHTML = table(
    ["任务", "状态", "提交人", "操作"],
    data.items.map((job) => [
      job.id,
      `<span class="${statusClass(job.status)}">${label("job", job.status)}</span>`,
      job.created_by,
      `<button data-job="${job.id}">查看方案</button>`,
    ])
  );
  $("jobTable").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      setTab("workspace");
      showJob(button.dataset.job);
    });
  });
}

async function showJob(jobId) {
  const job = await api(`/api/jobs/${jobId}`);
  state.lastJob = job;
  if (!job.result && ["queued", "running"].includes(job.status)) {
    $("resultEmpty").classList.remove("hidden");
    $("resultView").classList.add("hidden");
    $("resultEmpty").textContent = `正在求解，当前状态：${label("job", job.status)}`;
    updateGuide();
    return;
  }
  $("resultEmpty").classList.add("hidden");
  $("resultView").classList.remove("hidden");
  const result = job.result || {};
  $("resultJob").textContent = job.id;
  $("resultStatus").textContent = `${label("job", job.status)} · ${label("solver", result.status)}`;
  $("resultObjective").textContent = result.objective ?? "—";
  $("resultTime").textContent = result.wall_time_seconds != null ? `${result.wall_time_seconds.toFixed(3)} 秒` : "—";
  $("resultMessage").textContent = result.message || job.error || "";
  const hints = result.infeasibility_hints || [];
  $("hintBox").innerHTML = hints.length
    ? `<h4>为什么没有可行方案</h4><ul>${hints.map((hint) => `<li>${hint.description || hint.constraint_id || ""}</li>`).join("")}</ul>`
    : "";
  renderBusinessResult(job, result);
  const assignments = Object.entries(result.assignments || {});
  $("assignmentTable").innerHTML = table(
    ["变量", "取值"],
    assignments.slice(0, 200).map(([name, value]) => [name, value])
  );
  $("stepResult").scrollIntoView({ behavior: "smooth", block: "start" });
  updateGuide();
}

function renderBusinessResult(job, result) {
  const assignments = result.assignments || {};
  const box = $("businessResult");
  if (!Object.keys(assignments).length) {
    box.innerHTML = `<p class="hint">暂无方案。</p>`;
    return;
  }
  const rosterKeys = Object.keys(assignments).filter((name) => /^n\d+_d\d+_/.test(name) && assignments[name] === 1);
  if (rosterKeys.length) {
    const days = Math.max(...rosterKeys.map((name) => Number(name.split("_")[1].slice(1)))) + 1;
    const nurses = Math.max(...rosterKeys.map((name) => Number(name.split("_")[0].slice(1)))) + 1;
    const labels = { early: "早", late: "中", night: "夜", off: "休" };
    let html = `<div class="legend"><span>早 = 早班</span><span>中 = 中班</span><span>夜 = 夜班</span><span>休 = 休息</span></div>`;
    html += `<div class="roster"><div class="roster-row"><div></div>${Array.from({ length: days }, (_, day) => `<div class="cell">第${day + 1}天</div>`).join("")}</div>`;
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
    box.innerHTML = `<ul class="assign-list">${assigned.map((name) => {
      const match = name.match(/^x_w(\d+)_t(\d+)$/);
      if (!match) return `<li>${name}</li>`;
      const worker = workers[Number(match[1])] || `成员${Number(match[1]) + 1}`;
      const task = tasks[Number(match[2])] || `任务${Number(match[2]) + 1}`;
      return `<li>${worker} 负责 ${task}</li>`;
    }).join("")}</ul>`;
    return;
  }
  box.innerHTML = `<p class="hint">已返回全部变量赋值，可在下方技术明细中核对。</p>`;
}

function pollJob(jobId) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    const job = await api(`/api/jobs/${jobId}`);
    if (!["queued", "running"].includes(job.status)) {
      clearInterval(state.pollTimer);
      await showJob(jobId);
      toast(job.status === "succeeded" ? "求解完成，请查看建议方案" : `求解结束：${label("job", job.status)}`);
    } else {
      $("resultEmpty").textContent = `正在求解，当前状态：${label("job", job.status)}`;
    }
  }, 600);
}

async function refreshGovernance() {
  const models = await api("/api/models");
  $("govModels").innerHTML = table(
    ["模型", "最新版本", "校验", "确认状态", "创建人"],
    models.items.map((model) => [
      model.name,
      `第 ${model.latest_version} 版`,
      model.latest ? label("validation", model.latest.validation_status) : "",
      model.latest ? label("review", model.latest.review_status) : "",
      model.created_by,
    ])
  );
  const audit = await api("/api/audit");
  $("auditTable").innerHTML = table(
    ["时间", "操作人", "动作", "对象"],
    audit.items.map((item) => [item.at.replace("T", " ").slice(0, 19), item.actor, label("action", item.action), item.entity_id])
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
  toast("回调地址已登记");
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
updateGuide();
loadMeta().catch((error) => toast(error.message));
