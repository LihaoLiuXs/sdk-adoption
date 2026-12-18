"""Public HTTP acquisition. Preserve dated, hash-addressed request receipts."""

import json
import os
import random
import re
import shutil
import subprocess
import time
import tomllib
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from public_sources import public_evidence
from archive import blob, contents, digest, now, read, save

REPO = "salesforce/multicloud-py"
GROUP = "com.salesforce.multicloudj"
# Candidates still require corroborating PyPI project links on every collection.
SEED = """aws-common blob blob-ali blob-aws blob-gcp common docstore docstore-aws
docstore-gcp-firestore gcp-common iam iam-aws iam-gcp pubsub pubsub-ali pubsub-aws
pubsub-gcp sts sts-ali sts-aws sts-gcp blob-alibaba pubsub-alibaba sts-alibaba""".split()


def normalized(name):
    return re.sub("[-_.]+", "-", name.lower())


def github_path(u):
    return urlsplit(u).path.lower().rstrip("/").removesuffix(".git")


def associated(info, name):
    links = (info.get("project_urls") or {}).values()
    return normalized(info["name"]) == name and any(
        urlsplit(u).hostname == "github.com" and github_path(u) == "/" + REPO
        for u in links
        if isinstance(u, str)
    )


def http(url):
    with urlopen(
        Request(
            url,
            headers={
                "User-Agent": "sdk-adoption/1 (monthly public evidence collector)"
            },
        ),
        timeout=15,
    ) as r:
        data = r.read(12_000_001)
    if len(data) > 12_000_000:
        raise ValueError("Response size limit")
    return data


def fetch(root, requests, url, kind, subject, gh=False):
    cache = root / "cache" / digest(url.encode())
    receipt = read(cache) if cache.exists() else {}
    if receipt.get("fetched", "")[:10] == now()[:10]:
        requests.append(receipt)
        return json.loads(contents(root, receipt["sha256"]))
    status, code = "error", None
    for attempt in range(2):
        try:
            if gh and shutil.which("gh"):
                proc = subprocess.run(
                    ["gh", "api", "--hostname", "github.com", url],
                    capture_output=True,
                    timeout=25,
                    env={**os.environ, "GH_PROMPT_DISABLED": "1"},
                )
                if proc.returncode:
                    msg = proc.stderr.lower()
                    status = (
                        "rate_limited"
                        if b"rate limit" in msg
                        else "unauthorized"
                        if any(x in msg for x in [b"401", b"403", b"token", b"login"])
                        else "error"
                    )
                    break
                data = proc.stdout
            else:
                data = http(url)
            obj = json.loads(data)
            if (
                kind.startswith("clickpy_")
                and isinstance(obj, dict)
                and obj.get("exception")
            ):
                status, code = "incomplete_query", 200
                break
            result = dict(
                kind=kind,
                subject=subject,
                url=url,
                status="available",
                http=200,
                fetched=now(),
                sha256=blob(root, data),
            )
            save(cache, result)
            requests.append(result)
            return obj
        except HTTPError as e:
            code = e.code
            status = {
                401: "unauthorized",
                403: "unauthorized",
                404: "not_found",
                429: "rate_limited",
            }.get(code, "error")
            if kind.startswith("clickpy_"):
                # The replica can use a 5xx for deterministic query budget errors.
                status = "query_failed"
                break
            if code < 500:
                break
        except (TimeoutError, URLError, OSError, subprocess.TimeoutExpired, ValueError):
            pass
        time.sleep(random.uniform(0.5, 1.5))
    requests.append(
        dict(
            kind=kind, subject=subject, url=url, status=status, http=code, fetched=now()
        )
    )
    return None


def queries():
    for sdk, term in [
        ("python", "multicloud-py"),
        ("java", "com.salesforce.multicloudj"),
    ]:
        yield sdk, "repositories", f'"{term}" in:readme is:public -org:salesforce'
        yield sdk, "issues", f'"{term}" is:public -org:salesforce'


def probe_repositories(root, requests, sdk, names):
    # REST code search uses legacy syntax. Scope each probe to a repository
    # already identified as public by repository search.
    term = "multicloud-py" if sdk == "python" else "com.salesforce.multicloudj"
    probe_start = now()
    for name in names[:6]:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
            continue
        query = urlencode(dict(q=f'"{term}" repo:{name}', per_page=100))
        data = fetch(
            root,
            requests,
            "https://api.github.com/search/code?" + query,
            "search_code",
            sdk,
            True,
        )
        if isinstance(data, dict) and (
            data.get("incomplete_results") or data.get("total_count", 0) > 100
        ):
            requests[-1] = {**requests[-1], "status": "partial"}
        if requests[-1]["status"] in ("rate_limited", "unauthorized"):
            break
        fetch(
            root,
            requests,
            f"https://api.github.com/repos/{name}/releases?per_page=5",
            "releases",
            sdk,
            True,
        )
        if requests[-1].get("fetched", "") >= probe_start:
            time.sleep(6.1)


def package_candidates(get, requests):
    names = {"multicloud-py-" + s for s in SEED}
    tree = get(
        f"https://api.github.com/repos/{REPO}/git/trees/main?recursive=1",
        "tree",
        "python",
        True,
    )
    if isinstance(tree, dict):
        if tree.get("truncated"):
            requests[-1] = {**requests[-1], "status": "partial"}
        sha = tree.get("sha", "")
        for row in tree.get("tree", []):
            path = row["path"]
            if re.fullmatch(
                r"packages/[\w.-]+/[\w.-]+/pyproject\.toml", path
            ) and re.fullmatch("[0-9a-f]{40}", sha):
                # Discover declared package names from an immutable upstream revision.
                url = f"https://api.github.com/repos/{REPO}/contents/{path}?ref={sha}"
                entry = get(url, "definition", path, True)
                if entry:
                    import base64

                    try:
                        project = tomllib.loads(
                            base64.b64decode(entry["content"]).decode()
                        )["project"]
                        name = normalized(project["name"])
                        if re.fullmatch(r"multicloud-py-[a-z0-9-]+", name):
                            names.add(name)
                    except (ValueError, KeyError, TypeError):
                        requests[-1] = {**requests[-1], "status": "schema_error"}
    return names


def acquire(root, months):
    requests = []

    def get(url, kind, subject, gh=False):
        return fetch(root, requests, url, kind, subject, gh)

    names = package_candidates(get, requests)
    verified = {}
    throttled = False
    for name in sorted(names):
        meta = get(f"https://pypi.org/pypi/{name}/json", "metadata", name)
        if not meta:
            # Preserve archived, previously validated data as stale during outages.
            prior = (
                root
                / "cache"
                / digest(
                    f"https://pypistats.org/api/packages/{name}/overall?mirrors=false".encode()
                )
            )
            if prior.exists():
                requests.append(
                    dict(
                        kind="downloads",
                        subject=name,
                        url=read(prior)["url"],
                        status="metadata_unavailable",
                        fetched=now(),
                    )
                )
            continue
        try:
            valid = associated(meta["info"], name)
        except (ValueError, KeyError, TypeError, AttributeError):
            valid = False
        if not valid:
            requests[-1] = {**requests[-1], "status": "unverified_package"}
            continue
        verified[name] = meta["info"]["version"]
        url = f"https://pypistats.org/api/packages/{name}/overall?mirrors=false"
        if throttled:
            requests.append(
                dict(
                    kind="downloads",
                    subject=name,
                    url=url,
                    status="rate_limited",
                    fetched=now(),
                )
            )
        else:
            get(url, "downloads", name)
            throttled = requests[-1]["status"] == "rate_limited"
            time.sleep(0.35)
    public_evidence(get, verified, months)
    discovered = {"python": [], "java": []}
    for sdk, kind, query in queries():
        for page in range(1, 4):
            params = urlencode(dict(q=query, per_page=100, page=page))
            data = get(
                f"https://api.github.com/search/{kind}?{params}",
                "search_" + kind,
                sdk,
                True,
            )
            if not isinstance(data, dict) or not isinstance(data.get("items"), list):
                break
            if kind == "repositories":
                discovered[sdk].extend(
                    r["full_name"] for r in data["items"] if r.get("private") is False
                )
            if data.get("incomplete_results") or (
                page == 3 and data["total_count"] > 300
            ):
                requests[-1] = {**requests[-1], "status": "partial"}
            if page * 100 >= data["total_count"] or len(data["items"]) < 100:
                break
    for sdk, names in discovered.items():
        probe_repositories(root, requests, sdk, names)
    return requests
