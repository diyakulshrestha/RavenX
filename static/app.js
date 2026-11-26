const defaultOwner = document.body.dataset.defaultOwner;
const defaultRepo = document.body.dataset.defaultRepo;

const inputOwner = document.getElementById("inputOwner");
const selectRepo = document.getElementById("selectRepo");
const repoSelectorForm = document.getElementById("repoSelectorForm");
const selectorStatus = document.getElementById("selectorStatus");

const liveSiteBtn = document.getElementById("liveSiteBtn");
const actionsLink = document.getElementById("actionsLink");
const allRunsLink = document.getElementById("allRunsLink");
const repoFullLink = document.getElementById("repoFullLink");
const latestShaLink = document.getElementById("latestShaLink");
const latestRunStatus = document.getElementById("latestRunStatus");
const uptimeValue = document.getElementById("uptimeValue");
const latestCommitMsg = document.getElementById("latestCommitMsg");
const lastSynced = document.getElementById("lastSynced");

const pipelineRow = document.getElementById("pipelineRow");
const activityTitle = document.getElementById("activityTitle");
const runsList = document.getElementById("runsList");
const httpStatusValue = document.getElementById("httpStatusValue");
const latencyValue = document.getElementById("latencyValue");
const healthJsonBox = document.getElementById("healthJsonBox");
const headerStatusText = document.getElementById("headerStatusText");
const headerPulse = document.getElementById("headerPulse");
const btnTheme = document.getElementById("btnTheme");

let currentOwner = defaultOwner;
let currentRepo = defaultRepo;
let currentBranch = "main";
let repoBranches = {};
let lastHealthOk = true;
let lastHealthMs = 0;

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatUptime(totalSeconds) {
  const secs = Math.floor(Number(totalSeconds) || 0);
  const mins = Math.floor(secs / 60);
  const rem = secs % 60;
  if (mins === 0) return `${rem}s`;
  const hrs = Math.floor(mins / 60);
  return hrs === 0 ? `${mins}m ${rem}s` : `${hrs}h ${mins % 60}m`;
}

function statusKind(conclusion) {
  if (conclusion === "success" || conclusion === "healthy") return "ok";
  if (conclusion === "failure" || conclusion === "cancelled") return "err";
  if (conclusion === "in_progress" || conclusion === "queued") return "warn";
  return "";
}

function updateRepoLinks(owner, repo, deployUrl = null) {
  const base = `https://github.com/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`;
  repoFullLink.textContent = `${owner}/${repo}`;
  repoFullLink.href = base;
  actionsLink.href = `${base}/actions`;
  allRunsLink.href = `${base}/actions`;
  if (deployUrl) {
    liveSiteBtn.href = deployUrl;
    liveSiteBtn.hidden = false;
  } else {
    liveSiteBtn.hidden = true;
  }
}

function renderPipelineStages(gh, healthOk, healthMs) {
  const latest = gh && gh.latest;
  const latestCommit = gh && gh.latest_commit;

  if (!latest) {
    const commitSha = latestCommit ? latestCommit.sha : "--";
    const commitAuthor = latestCommit ? latestCommit.author : currentOwner;
    const commitUrl = latestCommit ? latestCommit.html_url : repoFullLink.href;

    const fallbackStages = [
      {
        title: "GitHub Push",
        sub: `${currentBranch} · ${commitAuthor}`,
        badge: commitSha,
        kind: latestCommit ? "ok" : "",
        url: commitUrl,
      },
      {
        title: "GitHub Actions",
        sub: "No workflow runs",
        badge: "none",
        kind: "",
        url: actionsLink.href,
      },
      ...(gh && gh.deploy_url
        ? [
            {
              title: "Live Site",
              sub: new URL(gh.deploy_url).hostname,
              badge: "Open ↗",
              kind: "ok",
              url: gh.deploy_url,
            },
          ]
        : []),
      {
        title: "/health",
        sub: `${healthMs} ms`,
        badge: healthOk ? "200 OK" : "ERR",
        kind: healthOk ? "ok" : "err",
        url: "/health",
      },
    ];

    pipelineRow.innerHTML = fallbackStages
      .map((stage, idx) => {
        const num = String(idx + 1).padStart(2, "0");
        const conn =
          idx < fallbackStages.length - 1
            ? `<div class="connector ${stage.kind === "ok" ? "ok" : ""}"></div>`
            : "";
        return `
          <a class="stage-node ${stage.kind}" href="${escapeHtml(stage.url)}" target="_blank" rel="noopener">
            <div class="stage-top">
              <span class="stage-num">${num}</span>
              <span class="stage-badge ${stage.kind}">${escapeHtml(stage.badge)}</span>
            </div>
            <strong>${escapeHtml(stage.title)}</strong>
            <span class="stage-sub">${escapeHtml(stage.sub)}</span>
          </a>
          ${conn}
        `;
      })
      .join("");
    return;
  }

  const jobs = gh.jobs_list || [];
  const stages = [
    {
      title: "GitHub Push",
      sub: `${latest.branch || currentBranch} · ${latest.author}`,
      badge: latest.sha,
      kind: "ok",
      url: latest.html_url,
    },
    ...jobs.map((j) => ({
      title: j.name,
      sub: j.status,
      badge: j.conclusion,
      kind: statusKind(j.conclusion),
      url: j.html_url || latest.html_url,
    })),
    ...(gh.deploy_url
      ? [
          {
            title: "Live Deployment",
            sub: new URL(gh.deploy_url).hostname,
            badge: "Open ↗",
            kind: "ok",
            url: gh.deploy_url,
          },
        ]
      : []),
    {
      title: "/health",
      sub: `${healthMs} ms`,
      badge: healthOk ? "200 OK" : "ERR",
      kind: healthOk ? "ok" : "err",
      url: "/health",
    },
  ];

  pipelineRow.innerHTML = stages
    .map((stage, idx) => {
      const num = String(idx + 1).padStart(2, "0");
      const conn =
        idx < stages.length - 1
          ? `<div class="connector ${stage.kind === "err" ? "err" : stage.kind === "ok" ? "ok" : ""}"></div>`
          : "";
      return `
        <a class="stage-node ${stage.kind}" href="${escapeHtml(stage.url)}" target="_blank" rel="noopener">
          <div class="stage-top">
            <span class="stage-num">${num}</span>
            <span class="stage-badge ${stage.kind}">${escapeHtml(stage.badge)}</span>
          </div>
          <strong>${escapeHtml(stage.title)}</strong>
          <span class="stage-sub">${escapeHtml(stage.sub)}</span>
        </a>
        ${conn}
      `;
    })
    .join("");
}

function renderActivity(gh) {
  const runs = (gh && gh.runs) || [];
  if (runs.length > 0) {
    activityTitle.textContent = "Recent Workflow Runs";
    allRunsLink.href = `${repoFullLink.href}/actions`;
    runsList.innerHTML = runs
      .map((run) => {
        const kind = statusKind(run.conclusion);
        const when = run.created_at ? new Date(run.created_at).toLocaleString() : "";
        const msg = escapeHtml(run.message || run.name || "Workflow run");
        return `
          <a class="run-item" href="${escapeHtml(run.html_url)}" target="_blank" rel="noopener">
            <div class="run-left">
              <span class="run-msg">${msg}</span>
              <span class="run-meta mono">${escapeHtml(run.sha)} · ${escapeHtml(run.name)} · ${when}</span>
            </div>
            <span class="stage-badge ${kind}">${escapeHtml(run.conclusion)}</span>
          </a>
        `;
      })
      .join("");
    return;
  }

  const commits = (gh && gh.commits) || [];
  activityTitle.textContent = "Recent Commits";
  allRunsLink.href = `${repoFullLink.href}/commits`;
  if (commits.length === 0) {
    runsList.innerHTML = '<div class="muted">No commits or workflow runs found.</div>';
    return;
  }

  runsList.innerHTML = commits
    .map((c) => {
      const when = c.date ? new Date(c.date).toLocaleString() : "";
      return `
        <a class="run-item" href="${escapeHtml(c.html_url)}" target="_blank" rel="noopener">
          <div class="run-left">
            <span class="run-msg">${escapeHtml(c.message)}</span>
            <span class="run-meta mono">${escapeHtml(c.sha)} · ${escapeHtml(c.author)} · ${when}</span>
          </div>
          <span class="stage-badge ok">commit</span>
        </a>
      `;
    })
    .join("");
}

async function pingHealthOnly() {
  const start = performance.now();
  try {
    const res = await fetch("/health", { cache: "no-store" });
    const ms = Math.round(performance.now() - start);
    const health = await res.json();

    lastHealthOk = res.ok;
    lastHealthMs = ms;

    httpStatusValue.textContent = `${res.status} ${res.ok ? "OK" : "ERR"}`;
    httpStatusValue.className = `stage-badge ${res.ok ? "ok" : "err"}`;
    latencyValue.textContent = `${ms} ms`;
    uptimeValue.textContent = formatUptime(health.uptime_seconds);
    headerStatusText.textContent = res.ok ? "200 OK" : `${res.status}`;
    headerPulse.classList.toggle("error", !res.ok);
    healthJsonBox.textContent = JSON.stringify(health, null, 2);
  } catch (err) {
    lastHealthOk = false;
    headerStatusText.textContent = "Offline";
    headerPulse.classList.add("error");
    healthJsonBox.textContent = JSON.stringify({ error: err.message }, null, 2);
  }
}

async function loadReposForOwner(owner, preferredRepo = null, force = false) {
  selectorStatus.textContent = `Loading repositories for ${owner}...`;
  try {
    const suffix = force ? "&force=1" : "";
    const res = await fetch(`/api/repos?owner=${encodeURIComponent(owner)}${suffix}`, {
      cache: "no-store",
    });
    const data = await res.json();

    if (data.error) {
      selectorStatus.textContent = data.error;
      return false;
    }

    const repos = data.repos || [];
    if (repos.length === 0) {
      selectorStatus.textContent = `No public repositories found for ${owner}.`;
      selectRepo.innerHTML = "";
      return false;
    }

    repoBranches = {};
    repos.forEach((r) => {
      repoBranches[r.name] = r.default_branch || "main";
    });

    selectRepo.innerHTML = repos
      .map((r) => `<option value="${escapeHtml(r.name)}">${escapeHtml(r.name)}</option>`)
      .join("");

    const match = preferredRepo && repos.some((r) => r.name === preferredRepo);
    currentOwner = owner;
    currentRepo = match ? preferredRepo : repos[0].name;
    currentBranch = repoBranches[currentRepo] || "main";
    selectRepo.value = currentRepo;
    selectorStatus.textContent = `${repos.length} repositories loaded for ${owner}`;
    return true;
  } catch (err) {
    selectorStatus.textContent = `Failed to load repositories: ${err.message}`;
    return false;
  }
}

async function refreshPipeline(force = false) {
  updateRepoLinks(currentOwner, currentRepo);
  await pingHealthOnly();

  try {
    const suffix = force ? "&force=1" : "";
    const res = await fetch(
      `/api/pipeline?owner=${encodeURIComponent(currentOwner)}&repo=${encodeURIComponent(currentRepo)}${suffix}`,
      { cache: "no-store" }
    );
    const pipe = await res.json();

    if (pipe.github) {
      const gh = pipe.github;
      updateRepoLinks(currentOwner, currentRepo, gh.deploy_url || null);
      const latest = gh.latest;
      const latestCommit = gh.latest_commit;

      if (latest) {
        currentBranch = latest.branch || currentBranch;
        latestShaLink.textContent = latest.sha;
        latestShaLink.href = latest.html_url;
        latestCommitMsg.textContent = `${latest.sha} · ${latest.message || latest.branch}`;
        const kind = statusKind(latest.conclusion);
        latestRunStatus.textContent = latest.conclusion;
        latestRunStatus.style.color =
          kind === "ok" ? "var(--ok)" : kind === "err" ? "var(--err)" : "var(--warn)";
      } else if (latestCommit) {
        latestShaLink.textContent = latestCommit.sha;
        latestShaLink.href = latestCommit.html_url;
        latestCommitMsg.textContent = `${latestCommit.sha} · ${latestCommit.message}`;
        latestRunStatus.textContent = "none";
        latestRunStatus.style.color = "var(--muted)";
      } else {
        latestShaLink.textContent = "--";
        latestCommitMsg.textContent = `${currentOwner}/${currentRepo}`;
        latestRunStatus.textContent = "none";
        latestRunStatus.style.color = "var(--muted)";
      }

      renderPipelineStages(gh, lastHealthOk, lastHealthMs);
      renderActivity(gh);
    } else if (pipe.error) {
      latestShaLink.textContent = "--";
      latestCommitMsg.textContent = `${currentOwner}/${currentRepo}`;
      latestRunStatus.textContent = "unavailable";
      latestRunStatus.style.color = "var(--warn)";
      pipelineRow.innerHTML = `<div class="muted">${escapeHtml(pipe.error)}</div>`;
      runsList.innerHTML = `<div class="muted">${escapeHtml(pipe.error)}</div>`;
    }

    lastSynced.textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (err) {
    pipelineRow.innerHTML = `<div class="muted">${escapeHtml(err.message)}</div>`;
  }
}

repoSelectorForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const owner = inputOwner.value.trim();
  if (!owner) return;
  const ok = await loadReposForOwner(owner);
  if (ok) {
    await refreshPipeline();
  }
});

selectRepo.addEventListener("change", async () => {
  if (!selectRepo.value) return;
  currentRepo = selectRepo.value;
  currentBranch = repoBranches[currentRepo] || "main";
  await refreshPipeline();
});

btnTheme.addEventListener("click", () => {
  const root = document.documentElement;
  const isDark = root.getAttribute("data-theme") !== "light";
  root.setAttribute("data-theme", isDark ? "light" : "dark");
  btnTheme.textContent = isDark ? "🌙" : "☀";
});

document.getElementById("btnRefresh").addEventListener("click", () => refreshPipeline(true));

(async function init() {
  await loadReposForOwner(defaultOwner, defaultRepo);
  await refreshPipeline();
  setInterval(pingHealthOnly, 15000);
})();
