"""Download the ADempiere files Vouch needs into .cache/, at one pinned commit.

ADempiere is GPL v2, so its files are never committed to this repository.
Every file is checked against the git blob hash for the pinned commit.

Usage: python scripts/fetch_adempiere.py [--postgres]
"""

import argparse
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = "adempiere/adempiere"
COMMIT = "a38062c9319707c826518040104c9a438e364e91"
ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "adempiere"
BASE = "db/ddlutils/"
VIEWS = ("c_invoice_v", "c_payment_v")
DATA_TABLES = (
    "AD_CLIENTINFO",
    "C_CONVERSIONTYPE",
    "C_CURRENCY",
    "C_ELEMENTVALUE",
    "C_NONBUSINESSDAY",
    "C_PAYMENTTERM",
)


def http_get(url: str, tries: int = 4) -> bytes:
    """GET with a timeout; retries 429 and 5xx with growing, random waits."""
    headers = {"User-Agent": "source-importer"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(url, headers=headers)  # noqa: S310 (https addresses built here)
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                return response.read()
        except urllib.error.HTTPError as error:
            if attempt == tries or (error.code != 429 and error.code < 500):
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries:
                raise
        time.sleep(2**attempt + secrets.SystemRandom().random())
    raise AssertionError("unreachable")


def is_wanted(path: str, with_postgres: bool) -> bool:
    if not path.startswith(BASE):
        return False
    rest = path[len(BASE) :].lower()
    if rest == "adempiere-model.xml":
        return True
    if rest.startswith(("oracle/functions/", "oracle/procedures/")):
        return True
    if rest.startswith("oracle/views/"):
        return Path(rest).stem in VIEWS
    if rest.startswith("data/"):
        return Path(rest).stem.upper() in DATA_TABLES
    return with_postgres and rest.startswith(("postgresql/functions/", "postgresql/operators.sql"))


def git_blob_hash(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()  # git's own hash


def download(entry: dict) -> str:
    target = CACHE / entry["path"][len(BASE) :]
    if target.exists() and git_blob_hash(target.read_bytes()) == entry["sha"]:
        return "cached"
    data = http_get(f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{entry['path']}")
    if git_blob_hash(data) != entry["sha"]:
        raise RuntimeError(f"hash mismatch for {entry['path']}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return "downloaded"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="also fetch the PostgreSQL versions")
    args = parser.parse_args()
    url = f"https://api.github.com/repos/{REPO}/git/trees/{COMMIT}?recursive=1"
    tree = json.loads(http_get(url))
    if tree.get("truncated"):
        raise RuntimeError("GitHub returned an incomplete file list")
    wanted = [e for e in tree["tree"] if e["type"] == "blob" and is_wanted(e["path"], args.postgres)]
    with ThreadPoolExecutor(8) as pool:
        states = list(pool.map(download, wanted))
    print(f"{len(states)} files: {states.count('downloaded')} downloaded, {states.count('cached')} cached")


if __name__ == "__main__":
    main()
