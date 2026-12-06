"""Create, check and destroy temporary cloud resources (REQ-COST-02, 03).

`check` lists resources that carry the label `lab-temporary=true` and fails if any remain.
`create` runs `check` first and stops when something is left; otherwise it runs
`terraform apply` in infra/temporary and prints the destroy command and the expected hours.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

GCLOUD = os.environ.get("GCLOUD", str(Path.home() / "google-cloud-sdk/bin/gcloud"))
TF_DIR = Path(__file__).resolve().parents[3] / "infra" / "temporary"
LABEL_FILTER = "labels.lab-temporary=true"
EXPECTED_HOURS = 2  # a task store comparison fits in this window; destroy right after
# (gcloud arguments, how to read the name of a resource from one JSON entry)
LISTINGS: tuple[tuple[str, list[str]], ...] = (
    ("Cloud SQL", ["sql", "instances", "list"]),
    ("AlloyDB", ["alloydb", "clusters", "list"]),
)

Runner = Callable[[list[str]], str]


class LeftoverError(RuntimeError):
    """Raised when temporary resources are still present."""


def _gcloud(args: list[str]) -> str:
    proc = subprocess.run(
        [GCLOUD, *args, f"--filter={LABEL_FILTER}", "--format=json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gcloud {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def find_leftovers(run: Runner = _gcloud) -> list[str]:
    """Names of the labelled temporary resources that still exist. A failed listing raises:
    "could not check" must never read as "nothing is left"."""
    found: list[str] = []
    for kind, args in LISTINGS:
        for entry in json.loads(run(args) or "[]"):
            found.append(f"{kind}: {entry.get('name', '?')}")
    return found


def check(run: Runner = _gcloud) -> None:
    left = find_leftovers(run)
    if left:
        raise LeftoverError(
            "temporary resources remain; run `make tmp-destroy`:\n  " + "\n  ".join(left)
        )


def create(run: Runner = _gcloud, apply: Callable[[], None] | None = None) -> str:
    check(run)  # stops here when something is left
    (apply or _terraform_apply)()
    return (
        f"created. Expected use: about {EXPECTED_HOURS} hours.\n"
        "Delete with: make tmp-destroy  (then confirm with: make tmp-check)"
    )


def _terraform_apply() -> None:
    subprocess.run(["terraform", "apply"], cwd=TF_DIR, check=True)


def destroy() -> None:
    subprocess.run(["terraform", "destroy"], cwd=TF_DIR, check=True)


def main(argv: list[str]) -> int:
    if argv == ["check"]:
        action = check
    elif argv == ["create"]:
        action = lambda: print(create())  # noqa: E731
    elif argv == ["destroy"]:
        action = destroy
    else:
        print("usage: python -m experiments.tmp_resources check|create|destroy", file=sys.stderr)
        return 2
    try:
        action()
    except (LeftoverError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        return 1
    if argv == ["check"]:
        print("no temporary resources remain")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
