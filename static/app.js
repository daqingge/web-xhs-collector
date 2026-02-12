let currentJobId = null;
let aiEnabled = false;
let aiModel = null;
let aiProvider = null;

const keywordEl = document.getElementById("keyword");
const postLimitEl = document.getElementById("postLimit");
const statusEl = document.getElementById("status");
const collectBtn = document.getElementById("collectBtn");
const summaryEl = document.getElementById("summary");
const insightsEl = document.getElementById("insights");
const keywordsEl = document.getElementById("keywords");
const postBody = document.querySelector("#postTable tbody");
const questionEl = document.getElementById("question");
const askBtn = document.getElementById("askBtn");
const answerEl = document.getElementById("answer");
const historyBody = document.querySelector("#historyTable tbody");
const refreshHistoryBtn = document.getElementById("refreshHistoryBtn");
const clearHistoryBtn = document.getElementById("clearHistoryBtn");
const aiBadgeEl = document.getElementById("aiBadge");
const menuButtons = Array.from(document.querySelectorAll(".menu-l2[data-target]"));
const menuGroupToggles = Array.from(document.querySelectorAll(".menu-l1[data-group-toggle]"));

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.style.color = isError ? "#dc2626" : "#0f766e";
}

function setMenuActive(targetId) {
  menuButtons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.target === targetId);
  });
}

function setStepStates() {
  const hasJob = Number.isFinite(Number(currentJobId)) && Number(currentJobId) > 0;
  menuButtons.forEach((btn) => {
    const step = btn.dataset.step || "";
    btn.classList.remove("step-ready", "step-done");
    if (!hasJob) return;

    if (step === "collect") {
      btn.classList.add("step-done");
      return;
    }
    if (step === "history") {
      btn.classList.add("step-ready");
      return;
    }
    if (step === "report" || step === "posts" || step === "qa") {
      btn.classList.add("step-done");
    }
  });
}

function initMenu() {
  if (!menuButtons.length) return;

  menuGroupToggles.forEach((toggle) => {
    toggle.addEventListener("click", () => {
      const groupKey = toggle.dataset.groupToggle;
      if (!groupKey) return;
      const group = document.querySelector(`.menu-group[data-group="${groupKey}"]`);
      if (!group) return;
      group.classList.toggle("collapsed");
      toggle.setAttribute("aria-expanded", String(!group.classList.contains("collapsed")));
    });
  });

  menuButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.target;
      const el = document.getElementById(targetId);
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "start" });
      setMenuActive(targetId);
    });
  });

  const sections = menuButtons
    .map((btn) => document.getElementById(btn.dataset.target))
    .filter(Boolean);

  const observer = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (visible && visible.target && visible.target.id) {
        setMenuActive(visible.target.id);
      }
    },
    { threshold: [0.2, 0.5, 0.8], rootMargin: "-10% 0px -55% 0px" },
  );

  sections.forEach((section) => observer.observe(section));
  setStepStates();
}

function setAiBadge(report = null) {
  const reportAi = report && report.ai_enabled;
  const enabled = reportAi !== undefined ? reportAi : aiEnabled;
  if (enabled) {
    const providerLabel = aiProvider ? aiProvider.toUpperCase() : "AI";
    aiBadgeEl.textContent = `AI 分析已启用（${providerLabel}${aiModel ? ` / ${aiModel}` : ""}）`;
  } else {
    aiBadgeEl.textContent = "当前为规则分析模式（未配置 AI Provider Key）";
  }
}

function renderJob(job) {
  if (!job) return;

  currentJobId = job.id;
  const report = job.report || {};
  const summary = report.summary || {};

  setAiBadge(report);
  setStepStates();

  summaryEl.innerHTML = `
    <div class="card-list">
      <div class="card"><strong>帖子数</strong><div>${summary.total_posts || 0}</div></div>
      <div class="card"><strong>评论总数</strong><div>${summary.total_comments || 0}</div></div>
      <div class="card"><strong>一级评论</strong><div>${summary.top_level_comments || 0}</div></div>
      <div class="card"><strong>子评论</strong><div>${summary.sub_comments || 0}</div></div>
      <div class="card"><strong>帖均评论</strong><div>${summary.avg_comments_per_post || 0}</div></div>
    </div>
  `;

  const insightLines = report.insights || [];
  const recommendationLines = report.recommendations || [];
  const aiInsightLines = report.ai_insights || [];
  const aiRecommendationLines = report.ai_recommendations || [];
  const consumerNeeds = report.consumer_needs || [];
  const aiSummary = report.ai_summary || "";

  insightsEl.innerHTML = `
    <h3>洞察</h3>
    <ul>${insightLines.map((s) => `<li>${s}</li>`).join("")}</ul>
    <h3>建议</h3>
    <ul>${recommendationLines.map((s) => `<li>${s}</li>`).join("")}</ul>
    ${aiSummary ? `<h3>AI 总结</h3><p>${aiSummary}</p>` : ""}
    ${aiInsightLines.length ? `<h3>AI 洞察</h3><ul>${aiInsightLines.map((s) => `<li>${s}</li>`).join("")}</ul>` : ""}
    ${consumerNeeds.length ? `<h3>用户需求</h3><ul>${consumerNeeds.map((s) => `<li>${s}</li>`).join("")}</ul>` : ""}
    ${aiRecommendationLines.length ? `<h3>AI 建议</h3><ul>${aiRecommendationLines.map((s) => `<li>${s}</li>`).join("")}</ul>` : ""}
  `;

  const topKeywords = report.top_keywords || [];
  keywordsEl.innerHTML = `
    <h3>高频词</h3>
    <div class="card-list">
      ${topKeywords
        .map((item) => `<div class="card"><strong>${item.token}</strong><div>${item.count}</div></div>`)
        .join("")}
    </div>
  `;

  postBody.innerHTML = (job.posts || [])
    .map(
      (p) => `
      <tr>
        <td>${p.title || ""}</td>
        <td>${p.author || ""}</td>
        <td>${p.like_count || 0}</td>
        <td>${p.comment_count || 0}</td>
        <td>${p.collect_count || 0}</td>
      </tr>
    `,
    )
    .join("");
}

async function loadConfig() {
  try {
    const resp = await fetch("/api/config");
    const data = await resp.json();
    if (resp.ok) {
      aiEnabled = !!data.ai_enabled;
      aiModel = data.ai_model || null;
      aiProvider = data.ai_provider || null;
      setAiBadge();
    }
  } catch (_) {
    setAiBadge();
  }
}

async function loadHistory() {
  try {
    const resp = await fetch("/api/jobs");
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "加载历史失败");

    const jobs = data.jobs || [];
    historyBody.innerHTML = jobs
      .map(
        (j) => `
      <tr>
        <td>${j.id}</td>
        <td><span class="gradient-text">${j.keyword || ""}</span></td>
        <td>${j.post_limit || 0}</td>
        <td><span class="badge ${j.status === 'done' ? 'success' : 'warning'}">${j.status || ""}</span></td>
        <td>${j.created_at || ""}</td>
        <td>
          <div class="row-actions">
            <button class="secondary view-job-btn" data-id="${j.id}" onclick="window.viewJob(${j.id})">查看</button>
            <button class="danger-btn" data-id="${j.id}" onclick="window.deleteJob(${j.id})">删除</button>
          </div>
        </td>
      </tr>
    `,
      )
      .join("");

    if (!jobs.length) {
      historyBody.innerHTML = `<tr><td colspan="6">暂无历史任务</td></tr>`;
    }
  } catch (err) {
    setStatus(`历史加载失败: ${err.message}`, true);
  }
}

async function loadJob(jobId) {
  try {
    setStatus(`正在加载任务 ${jobId}...`);
    const resp = await fetch(`/api/jobs/${jobId}`);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "任务详情加载失败");
    renderJob(data);
    setStatus(`已加载历史任务 ${jobId}`);
  } catch (err) {
    setStatus(`加载任务失败: ${err.message}`, true);
  }
}

collectBtn.addEventListener("click", async () => {
  const keyword = keywordEl.value.trim();
  const postLimit = Number(postLimitEl.value || 20);

  if (!keyword) {
    setStatus("请先输入关键词", true);
    return;
  }

  answerEl.textContent = "";
  setStatus("正在采集与分析，时间可能较长，请稍候...");
  collectBtn.disabled = true;
  collectBtn.classList.add("loading");

  try {
    const resp = await fetch("/api/collect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keyword, post_limit: postLimit }),
    });
    const data = await resp.json();

    if (!resp.ok) {
      throw new Error(data.error || "采集失败");
    }

    renderJob(data);
    setStatus(`<span class="badge success">采集完成</span> 任务ID: ${data.id}`);
    await loadHistory();
  } catch (err) {
    setStatus(`<span class="badge error">失败</span> ${err.message}`, true);
  } finally {
    collectBtn.disabled = false;
    collectBtn.classList.remove("loading");
  }
});

askBtn.addEventListener("click", async () => {
  if (!currentJobId) {
    answerEl.textContent = "请先完成一次采集或从历史任务中选择。";
    return;
  }

  const q = questionEl.value.trim();
  if (!q) {
    answerEl.textContent = "请输入问题。";
    return;
  }

  answerEl.textContent = "分析中...";
  askBtn.disabled = true;
  askBtn.classList.add("loading");

  try {
    const resp = await fetch(`/api/jobs/${currentJobId}/ask?q=${encodeURIComponent(q)}`);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "提问失败");
    const mode = data.answer_mode ? `\n\n[模式] ${data.answer_mode}` : "";
    answerEl.textContent = (data.answer || "暂无结果") + mode;
  } catch (err) {
    answerEl.textContent = `失败: ${err.message}`;
  } finally {
    askBtn.disabled = false;
    askBtn.classList.remove("loading");
  }
});

window.viewJob = async function (id) {
  const jobId = Number(id);
  if (!jobId) return;
  await loadJob(jobId);
};

window.deleteJob = async function (id) {
  const jobId = Number(id);
  if (!jobId) return;
  if (!window.confirm(`确认删除任务 ${jobId} 及其历史数据吗？`)) return;

  try {
    const resp = await fetch(`/api/jobs/${jobId}`, { method: "DELETE" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "删除失败");

    if (currentJobId === jobId) {
      currentJobId = null;
      summaryEl.innerHTML = "";
      insightsEl.innerHTML = "";
      keywordsEl.innerHTML = "";
      postBody.innerHTML = "";
      answerEl.textContent = "";
      setStepStates();
    }

    await loadHistory();
    setStatus(`任务 ${jobId} 已删除`);
  } catch (err) {
    setStatus(`删除失败: ${err.message}`, true);
  }
};

refreshHistoryBtn.addEventListener("click", async () => {
  await loadHistory();
  setStatus("历史任务已刷新");
});

clearHistoryBtn.addEventListener("click", async () => {
  if (!window.confirm("确认清空全部历史任务、帖子和评论吗？此操作不可恢复。")) return;

  try {
    const resp = await fetch("/api/jobs", { method: "DELETE" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "清空失败");

    currentJobId = null;
    summaryEl.innerHTML = "";
    insightsEl.innerHTML = "";
    keywordsEl.innerHTML = "";
    postBody.innerHTML = "";
    answerEl.textContent = "";
    setStepStates();

    await loadHistory();
    setStatus(`历史已清空（任务${data.jobs_deleted || 0}，帖子${data.posts_deleted || 0}，评论${data.comments_deleted || 0}）`);
  } catch (err) {
    setStatus(`清空失败: ${err.message}`, true);
  }
});

(async function init() {
  initMenu();
  await loadConfig();
  await loadHistory();
  setStepStates();
})();
