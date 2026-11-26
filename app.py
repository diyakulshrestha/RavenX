import json
import os
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

START_TIME = time.time()
VERSION = os.environ.get("APP_VERSION", "3.0")

_DEFAULT_FULL_REPO = os.environ.get("GITHUB_REPO", "aishwarya-23-bansal/ci-cd-pipeline")
if "/" in _DEFAULT_FULL_REPO:
    DEFAULT_OWNER, DEFAULT_REPO = _DEFAULT_FULL_REPO.split("/", 1)
else:
    DEFAULT_OWNER = os.environ.get("GITHUB_OWNER", "aishwarya-23-bansal")
    DEFAULT_REPO = _DEFAULT_FULL_REPO

GIT_SHA = (
    os.environ.get("RENDER_GIT_COMMIT")
    or os.environ.get("GIT_SHA")
    or ""
)
ENVIRONMENT = "render" if os.environ.get("RENDER") else os.environ.get("APP_ENV", "local")

_VALID_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_DEPLOY_URL_RE = re.compile(
    r"https?://[A-Za-z0-9_.-]+\.(?:onrender\.com|vercel\.app|netlify\.app|github\.io|railway\.app|fly\.dev|herokuapp\.com)(?:/[A-Za-z0-9_./?=&%-]*)?"
)
_CACHE = {}
CACHE_TTL_SECONDS = 120


def _discover_deploy_url(owner, repo, homepage=None):
    """Find a repository's live deployment URL from env, GitHub homepage, or repo page."""
    if homepage and homepage.startswith(("http://", "https://")):
        return homepage
    if owner == DEFAULT_OWNER and repo == DEFAULT_REPO:
        return (
            os.environ.get("DEPLOY_URL")
            or os.environ.get("RENDER_EXTERNAL_URL")
            or "https://automated-cicd-pipeline-t9lc.onrender.com/"
        )
    try:
        repo_html = _http_get_text(f"https://github.com/{owner}/{repo}")
        about = re.search(
            r'rel="noopener noreferrer nofollow"[^>]*href="(https?://[^"]+)"',
            repo_html,
        )
        if about:
            return about.group(1)
        match = _DEPLOY_URL_RE.search(repo_html)
        if match:
            return match.group(0)
    except (urllib.error.URLError, TimeoutError):
        pass
    return None


def _http_get_text(url, headers=None):
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "Mozilla/5.0 (ps3-cicd-dashboard)"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _github_get(url):
    """Fetch JSON from the public GitHub REST API."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ps3-cicd-dashboard",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return json.loads(_http_get_text(url, headers=headers))


def _get_cached(key, loader, force=False):
    now = time.time()
    entry = _CACHE.get(key)
    if not force and entry and (now - entry["ts"]) < CACHE_TTL_SECONDS:
        return entry["data"]
    data = loader()
    _CACHE[key] = {"ts": now, "data": data}
    return data


def _format_http_error(exc, context="GitHub"):
    if exc.code == 404:
        return f"{context} not found (404)"
    if exc.code == 403:
        return "GitHub API rate limit reached (403)."
    return f"GitHub error ({exc.code})"


def _fetch_repos_via_web(owner):
    """Fallback: list public repositories from github.com/<owner>?tab=repositories."""
    html = _http_get_text(f"https://github.com/{owner}?tab=repositories")
    pattern = re.compile(
        rf'href="/{re.escape(owner)}/([A-Za-z0-9_.-]+)"\s+itemprop="name codeRepository"'
    )
    names = list(dict.fromkeys(pattern.findall(html)))
    return [
        {
            "name": name,
            "full_name": f"{owner}/{name}",
            "default_branch": "main",
            "html_url": f"https://github.com/{owner}/{name}",
            "updated_at": None,
        }
        for name in names
    ]


def _fetch_commits_via_atom(owner, repo):
    """Fallback: fetch recent commits from github.com/<owner>/<repo>/commits.atom."""
    xml_text = _http_get_text(f"https://github.com/{owner}/{repo}/commits.atom")
    root = ET.fromstring(xml_text)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    commits = []
    for entry in root.findall("a:entry", ns)[:6]:
        entry_id = (entry.findtext("a:id", "", ns) or "").strip()
        sha = entry_id.split("/")[-1][:7]
        title = (entry.findtext("a:title", "", ns) or "").strip()[:70]
        updated = (entry.findtext("a:updated", "", ns) or "").strip()
        author_el = entry.find("a:author/a:name", ns)
        author = (author_el.text or "unknown").strip() if author_el is not None else "unknown"
        link_el = entry.find("a:link", ns)
        html_url = link_el.attrib.get("href") if link_el is not None else f"https://github.com/{owner}/{repo}"
        commits.append(
            {
                "sha": sha,
                "message": title,
                "author": author,
                "date": updated,
                "html_url": html_url,
            }
        )
    return commits


def _normalize_enum(val, prefix):
    if not val:
        return "unknown"
    text = val.replace(prefix, "").lower()
    return text


def _fetch_pipeline_via_web(owner, repo):
    """Fallback: parse public Actions embeddedData + commits.atom without REST API quota."""
    base_web = f"https://github.com/{owner}/{repo}"
    html = _http_get_text(f"{base_web}/actions")
    match = re.search(
        r'<script type="application/json" data-target="react-app\.embeddedData">(.+?)</script>',
        html,
    )
    raw_runs = []
    if match:
        embedded = json.loads(match.group(1))
        raw_runs = (
            embedded.get("payload", {})
            .get("allWorkflowRunsRoute", {})
            .get("workflowRuns", [])
        )

    runs = []
    for r in raw_runs[:8]:
        state = r.get("state") or {}
        desc = r.get("description") or {}
        branch_info = r.get("branch") or {}
        created = r.get("createdAt") or {}
        status = _normalize_enum(state.get("status"), "WORKFLOW_RUN_STATUS_")
        conclusion = _normalize_enum(state.get("conclusion"), "WORKFLOW_RUN_CONCLUSION_")
        if conclusion == "unknown":
            conclusion = status
        run_url = r.get("runUrl") or f"/{owner}/{repo}/actions/runs/{r.get('id')}"
        runs.append(
            {
                "id": r.get("id"),
                "name": r.get("name") or r.get("workflowName") or "Workflow",
                "status": status,
                "conclusion": conclusion,
                "sha": (desc.get("linkText") or "")[:7] or "--",
                "branch": branch_info.get("title") or "main",
                "event": desc.get("action") or "push",
                "message": (r.get("title") or "")[:70],
                "author": desc.get("actorName") or owner,
                "created_at": created.get("timestamp"),
                "html_url": f"https://github.com{run_url}",
            }
        )

    jobs = {}
    jobs_list = []
    commits = []
    latest_commit = None

    if runs:
        latest_id = runs[0]["id"]
        try:
            run_html = _http_get_text(f"{base_web}/actions/runs/{latest_id}")
            job_blocks = re.findall(
                rf'(actions/runs/{re.escape(str(latest_id))}/job/\d+)".*?aria-label="([^"]*?)".*?data-target="streaming-graph-job\.name">\s*([^<\n]+)',
                run_html,
                re.S,
            )
            for job_path, aria_label, job_name in job_blocks:
                label = aria_label.lower()
                if "success" in label:
                    conc = "success"
                    st = "completed"
                elif "fail" in label:
                    conc = "failure"
                    st = "completed"
                elif "skip" in label:
                    conc = "skipped"
                    st = "completed"
                elif "progress" in label or "running" in label:
                    conc = "in_progress"
                    st = "in_progress"
                else:
                    conc = runs[0]["conclusion"]
                    st = runs[0]["status"]

                clean_name = job_name.strip()
                job_info = {
                    "name": clean_name,
                    "status": st,
                    "conclusion": conc,
                    "html_url": f"{base_web}/{job_path}",
                }
                jobs[clean_name] = job_info
                jobs_list.append(job_info)
        except urllib.error.HTTPError:
            pass

        latest_commit = {
            "sha": runs[0]["sha"],
            "message": runs[0]["message"],
            "author": runs[0]["author"],
            "branch": runs[0]["branch"],
            "html_url": runs[0]["html_url"],
        }
    else:
        try:
            commits = _fetch_commits_via_atom(owner, repo)
            if commits:
                latest_commit = commits[0]
        except (urllib.error.HTTPError, ET.ParseError):
            commits = []

    deploy_url = _discover_deploy_url(owner, repo)

    return {
        "owner": owner,
        "repo": repo,
        "full_name": f"{owner}/{repo}",
        "deploy_url": deploy_url,
        "latest": runs[0] if runs else None,
        "latest_commit": latest_commit,
        "jobs": jobs,
        "jobs_list": jobs_list,
        "runs": runs,
        "commits": commits,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def fetch_owner_repos(owner, force=False):
    """Fetch public repositories for a GitHub user (REST API with web fallback)."""
    def _load():
        try:
            url = f"https://api.github.com/users/{owner}/repos?sort=updated&per_page=50"
            raw = _github_get(url)
            non_forks = [
                {
                    "name": r.get("name"),
                    "full_name": r.get("full_name"),
                    "default_branch": r.get("default_branch") or "main",
                    "html_url": r.get("html_url"),
                    "updated_at": r.get("updated_at"),
                }
                for r in raw
                if not r.get("fork") or r.get("name") == DEFAULT_REPO
            ]
            if non_forks:
                return non_forks
            return [
                {
                    "name": r.get("name"),
                    "full_name": r.get("full_name"),
                    "default_branch": r.get("default_branch") or "main",
                    "html_url": r.get("html_url"),
                    "updated_at": r.get("updated_at"),
                }
                for r in raw
            ]
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                return _fetch_repos_via_web(owner)
            raise

    return _get_cached(f"repos:{owner}", _load, force=force)


def fetch_github_pipeline_data(owner, repo, force=False):
    """Fetch live workflow runs and fallback commits (REST API with web fallback)."""
    def _load():
        try:
            base = f"https://api.github.com/repos/{owner}/{repo}"
            runs_resp = _github_get(f"{base}/actions/runs?per_page=8")
            raw_runs = runs_resp.get("workflow_runs", [])

            runs = []
            for r in raw_runs:
                commit = r.get("head_commit") or {}
                runs.append(
                    {
                        "id": r.get("id"),
                        "name": r.get("name"),
                        "status": r.get("status"),
                        "conclusion": r.get("conclusion") or r.get("status"),
                        "sha": (r.get("head_sha") or "")[:7],
                        "branch": r.get("head_branch"),
                        "event": r.get("event"),
                        "message": (commit.get("message") or "").splitlines()[0][:70],
                        "author": (commit.get("author") or {}).get("name")
                        or (r.get("actor") or {}).get("login")
                        or "unknown",
                        "created_at": r.get("created_at"),
                        "html_url": r.get("html_url"),
                    }
                )

            jobs = {}
            jobs_list = []
            commits = []
            latest_commit = None

            if runs:
                latest_id = runs[0]["id"]
                jobs_resp = _github_get(f"{base}/actions/runs/{latest_id}/jobs")
                for j in jobs_resp.get("jobs", []):
                    job_info = {
                        "name": j.get("name"),
                        "status": j.get("status"),
                        "conclusion": j.get("conclusion") or j.get("status"),
                        "html_url": j.get("html_url"),
                    }
                    jobs[j.get("name")] = job_info
                    jobs_list.append(job_info)
                latest_commit = {
                    "sha": runs[0]["sha"],
                    "message": runs[0]["message"],
                    "author": runs[0]["author"],
                    "branch": runs[0]["branch"],
                    "html_url": runs[0]["html_url"],
                }
            else:
                try:
                    raw_commits = _github_get(f"{base}/commits?per_page=6")
                    for c in raw_commits:
                        c_info = c.get("commit") or {}
                        c_author = c_info.get("author") or {}
                        commits.append(
                            {
                                "sha": (c.get("sha") or "")[:7],
                                "message": (c_info.get("message") or "").splitlines()[0][:70],
                                "author": c_author.get("name")
                                or (c.get("author") or {}).get("login")
                                or "unknown",
                                "date": c_author.get("date"),
                                "html_url": c.get("html_url"),
                            }
                        )
                    if commits:
                        latest_commit = commits[0]
                except urllib.error.HTTPError:
                    commits = []

            homepage = None
            try:
                repo_meta = _github_get(base)
                homepage = (repo_meta.get("homepage") or "").strip() or None
            except urllib.error.HTTPError:
                pass
            deploy_url = _discover_deploy_url(owner, repo, homepage=homepage)

            return {
                "owner": owner,
                "repo": repo,
                "full_name": f"{owner}/{repo}",
                "deploy_url": deploy_url,
                "latest": runs[0] if runs else None,
                "latest_commit": latest_commit,
                "jobs": jobs,
                "jobs_list": jobs_list,
                "runs": runs,
                "commits": commits,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                return _fetch_pipeline_via_web(owner, repo)
            raise

    return _get_cached(f"pipeline:{owner}/{repo}", _load, force=force)


def get_health_payload():
    """Return real runtime health telemetry for this Flask instance."""
    return {
        "status": "healthy",
        "version": VERSION,
        "environment": ENVIRONMENT,
        "git_sha": GIT_SHA[:7] if GIT_SHA else "local",
        "uptime_seconds": round(time.time() - START_TIME, 2),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.route("/")
def home():
    """Render the generalized real-time GitHub Actions dashboard."""
    return render_template(
        "index.html",
        version=VERSION,
        default_owner=DEFAULT_OWNER,
        default_repo=DEFAULT_REPO,
        environment=ENVIRONMENT,
        git_sha=GIT_SHA[:7] if GIT_SHA else "local",
    )


@app.route("/health")
def health():
    """Health check endpoint monitored by Pytest and UptimeRobot."""
    return jsonify(get_health_payload()), 200


@app.route("/api/repos")
def api_repos():
    """List public repositories for a given GitHub account."""
    owner = (request.args.get("owner") or DEFAULT_OWNER).strip()
    force = request.args.get("force") == "1"
    if not _VALID_SEGMENT.match(owner):
        return jsonify({"repos": [], "error": "Invalid GitHub username"}), 400
    try:
        repos = fetch_owner_repos(owner, force=force)
        return jsonify({"owner": owner, "repos": repos, "error": None}), 200
    except urllib.error.HTTPError as exc:
        return jsonify({"owner": owner, "repos": [], "error": _format_http_error(exc, f"GitHub account {owner}")}), 200
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return jsonify({"owner": owner, "repos": [], "error": f"GitHub unavailable: {exc}"}), 200


@app.route("/api/pipeline")
def api_pipeline():
    """Expose live GitHub Actions workflow runs (or commits) for any selected owner/repo."""
    owner = (request.args.get("owner") or DEFAULT_OWNER).strip()
    repo = (request.args.get("repo") or DEFAULT_REPO).strip()
    force = request.args.get("force") == "1"
    if not _VALID_SEGMENT.match(owner) or not _VALID_SEGMENT.match(repo):
        return jsonify({"health": get_health_payload(), "github": None, "error": "Invalid owner or repo"}), 400

    health_data = get_health_payload()
    try:
        github_data = fetch_github_pipeline_data(owner, repo, force=force)
        return jsonify({"health": health_data, "github": github_data, "error": None}), 200
    except urllib.error.HTTPError as exc:
        return jsonify({"health": health_data, "github": None, "error": _format_http_error(exc, f"Repository {owner}/{repo}")}), 200
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return (
            jsonify(
                {
                    "health": health_data,
                    "github": None,
                    "error": f"GitHub unavailable: {exc}",
                }
            ),
            200,
        )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    app.run(host="0.0.0.0", port=port, debug=False)
