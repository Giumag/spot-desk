"""Conservative maintenance of known GitHub Actions runs.

Never retry a failed test, a manually cancelled job, or an obsolete SHA.
Only trusted workflow code uses the repository-scoped GITHUB_TOKEN.
"""
import json
import os
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

WORKFLOWS = {
    ".github/workflows/checks.yml",
    ".github/workflows/conversion.yml",
    ".github/workflows/download-integration.yml",
    ".github/workflows/package-probe.yml",
    ".github/workflows/license-evidence.yml",
}
BRANCHES = {"main", "probe/native-security", "probe/frozen-download"}
ACTIVE = {"queued", "in_progress", "requested", "waiting", "pending"}
REASON = "The job was not acquired by Runner of type hosted even after multiple attempts"
MAX_ATTEMPTS = 3


def eligible_job(job, annotations):
    if (job.get("conclusion") != "cancelled" or job.get("status") != "completed"
            or job.get("runner_id") or job.get("runner_name")
            or job.get("steps") != [] or "macos-15" not in job.get("labels", [])):
        return False
    errors = [a.get("message", "").strip().rstrip(".") for a in annotations
              if a.get("annotation_level") == "failure"]
    return bool(errors) and all(message == REASON for message in errors)


def trusted(run, repo):
    return (run.get("head_repository", {}).get("full_name") == repo
            and run.get("head_branch") in BRANCHES
            and run.get("path", "").split("@", 1)[0] in WORKFLOWS
            and run.get("event") in {"push", "workflow_dispatch"})


def obsolete(run, runs, head, repo):
    if not trusted(run, repo) or run.get("status") not in ACTIVE:
        return False
    if run["head_sha"] == head:
        return False
    return any(trusted(other, repo)
               and other["id"] > run["id"]
               and other["workflow_id"] == run["workflow_id"]
               and other["head_branch"] == run["head_branch"]
               and other["head_sha"] == head
               and other.get("conclusion") not in {"failure", "cancelled"}
               for other in runs)


class GitHub:
    def __init__(self):
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.root = "https://api.github.com/repos/" + self.repo
        self.token = os.environ["GH_TOKEN"]

    def request(self, path, method="GET"):
        req = Request(self.root + path, method=method,
                      headers={"Authorization": "Bearer " + self.token,
                               "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28",
                               "User-Agent": "SpotDesk-CI"})
        with urlopen(req, timeout=30) as response:
            data = response.read()
        return json.loads(data) if data else None

    def head(self, branch):
        return self.request("/git/ref/heads/" + quote(branch, safe="/"))["object"]["sha"]


def cancel_obsolete(api):
    runs = api.request("/actions/runs?per_page=100")["workflow_runs"]
    heads = {branch: api.head(branch) for branch in BRANCHES
             if any(trusted(r, api.repo) and r["head_branch"] == branch
                    and r["status"] in ACTIVE for r in runs)}
    for run in runs:
        branch = run.get("head_branch")
        if branch not in heads or not obsolete(run, runs, heads[branch], api.repo):
            continue
        # Re-read the run and branch immediately before changing state.
        current = api.request(f"/actions/runs/{run['id']}")
        if obsolete(current, runs, api.head(branch), api.repo):
            api.request(f"/actions/runs/{run['id']}/cancel", "POST")
            print(f"Cancellation requested for obsolete run {run['id']}")


def retry(api, run_id):
    run = api.request(f"/actions/runs/{int(run_id)}")
    if (not trusted(run, api.repo) or run["status"] != "completed"
            or run["conclusion"] not in {"cancelled", "failure"}
            or run["run_attempt"] >= MAX_ATTEMPTS
            or api.head(run["head_branch"]) != run["head_sha"]):
        print("Retry skipped: not a current, eligible completed run.")
        return
    jobs = api.request(f"/actions/runs/{run['id']}/jobs?filter=latest&per_page=100")["jobs"]
    if any(job.get("conclusion") not in {"success", "skipped", "cancelled"} for job in jobs):
        print("Retry skipped: another job failed or did not finish.")
        return
    for job in jobs:
        if (job.get("conclusion") != "cancelled" or job.get("runner_id")
                or job.get("runner_name") or job.get("steps") != []
                or "macos-15" not in job.get("labels", [])):
            continue
        url = job.get("check_run_url", "")
        match = re.fullmatch(re.escape(api.root) + r"/check-runs/(\d+)", url)
        if not match:
            continue
        annotations = api.request(f"/check-runs/{match.group(1)}/annotations?per_page=100")
        if not eligible_job(job, annotations):
            continue
        fresh = api.request(f"/actions/runs/{run['id']}")
        if (fresh["status"] != "completed" or fresh["run_attempt"] != run["run_attempt"]
                or api.head(run["head_branch"]) != run["head_sha"]):
            print("Retry skipped: state changed.")
            return
        api.request(f"/actions/jobs/{job['id']}/rerun", "POST")
        print(f"Requested retry of job {job['id']} (attempt {run['run_attempt'] + 1}).")
        return
    print("No explicitly confirmed runner-acquisition cancellation found.")


def main():
    api = GitHub()
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
        event = json.load(file)
    name = os.environ["GITHUB_EVENT_NAME"]
    if name == "workflow_run":
        retry(api, event["workflow_run"]["id"])
    elif name == "workflow_dispatch" and event.get("inputs", {}).get("run_id"):
        retry(api, int(event["inputs"]["run_id"]))
    else:
        cancel_obsolete(api)


if __name__ == "__main__":
    main()
