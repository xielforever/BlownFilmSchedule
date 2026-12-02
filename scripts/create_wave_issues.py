"""Parse docs/github-issues-wave2-wave3.md and create GitHub issues via gh CLI."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO = "xielforever/BlownFilmSchedule"
DOC = Path(__file__).resolve().parents[1] / "docs" / "github-issues-wave2-wave3.md"
BODIES_DIR = Path(__file__).resolve().parents[1] / ".github" / "issue-bodies"

EPIC_BODY_START = "## Epic"
WAVE2_START = "## Wave 2 Issues"
WAVE3_START = "## Wave 3 Issues"
DAG_START = "## 依赖 DAG"


def extract_section(text: str, start_marker: str, end_marker: str | None) -> str:
    i = text.find(start_marker)
    if i < 0:
        raise ValueError(f"Missing section: {start_marker}")
    i += len(start_marker)
    if end_marker:
        j = text.find(end_marker, i)
        if j < 0:
            j = len(text)
        return text[i:j].strip()
    return text[i:].strip()


def parse_epic(section: str) -> tuple[str, list[str], str]:
    title_m = re.search(r"\*\*标题\*\*:\s*`([^`]+)`", section)
    labels_m = re.search(r"\*\*标签\*\*:\s*`([^`]+)`", section)
    body_m = re.search(r"\*\*正文\*\*:\s*\n\n(.*)", section, re.DOTALL)
    if not title_m or not body_m:
        raise ValueError("Epic parse failed")
    title = title_m.group(1)
    labels = [x.strip() for x in labels_m.group(1).split(",")] if labels_m else []
    body = body_m.group(1).strip()
  # stop at next issue block
    body = re.split(r"\n---\n", body)[0].strip()
    return title, labels, body


def parse_wave_issues(section: str) -> list[dict]:
    issues = []
    chunks = re.split(r"(?:^|\n)### (W[23]-[A-Z]\d{3})", section)
    for i in range(1, len(chunks), 2):
        issue_id = chunks[i]
        block = chunks[i + 1]
        title_m = re.search(r"\*\*标题\*\*:\s*`([^`]+)`", block)
        labels_m = re.search(r"\*\*标签\*\*:\s*`([^`]+)`", block)
        body_m = re.search(r"\*\*正文\*\*:\s*\n\n(.*)", block, re.DOTALL)
        if not title_m or not body_m:
            continue
        title = title_m.group(1)
        labels = [x.strip() for x in labels_m.group(1).split(",")] if labels_m else []
        body = body_m.group(1).strip()
        body = re.split(r"\n---\n", body)[0].strip()
        milestone = "Wave 2 — Domain Model / Schema" if issue_id.startswith("W2") else "Wave 3 — Solver Correctness"
        if issue_id == "W3-S309":
            milestone = "Wave 3 — Solver Correctness"
        issues.append(
            {
                "id": issue_id,
                "title": title,
                "labels": labels,
                "body": body,
                "milestone": milestone,
            }
        )
    return issues


def gh_issue_create(title: str, labels: list[str], body_path: Path, milestone: str | None) -> int:
    cmd = [
        "gh",
        "issue",
        "create",
        "-R",
        REPO,
        "--title",
        title,
        "--body-file",
        str(body_path),
    ]
    for lb in labels:
        cmd.extend(["--label", lb])
    if milestone:
        cmd.extend(["--milestone", milestone])
    out = subprocess.check_output(cmd, text=True).strip()
    # https://github.com/owner/repo/issues/123
    return int(out.rsplit("/", 1)[-1])


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    epic_sec = extract_section(text, EPIC_BODY_START, WAVE2_START)
    w2_sec = extract_section(text, WAVE2_START, WAVE3_START)
    w3_sec = extract_section(text, WAVE3_START, DAG_START)

    epic_title, epic_labels, epic_body = parse_epic(epic_sec)
    wave2 = parse_wave_issues(w2_sec)
    wave3 = parse_wave_issues(w3_sec)

    BODIES_DIR.mkdir(parents=True, exist_ok=True)
    numbers: dict[str, int] = {}

    epic_path = BODIES_DIR / "epic.md"
    epic_path.write_text(epic_body, encoding="utf-8")
    numbers["Epic"] = gh_issue_create(epic_title, epic_labels, epic_path, None)

    for item in wave2 + wave3:
        path = BODIES_DIR / f"{item['id']}.md"
        path.write_text(item["body"], encoding="utf-8")
        numbers[item["id"]] = gh_issue_create(
            item["title"], item["labels"], path, item["milestone"]
        )
        print(f"{item['id']} -> #{numbers[item['id']]}", flush=True)

    # Epic body update with child issue list
    epic_lines = [
        epic_body,
        "",
        "### GitHub 子 Issue 索引",
        "",
        f"- Epic 跟踪: #{numbers['Epic']}",
        "",
    ]
    for item in wave2 + wave3:
        n = numbers[item["id"]]
        epic_lines.append(f"- **{item['id']}**: #{n} — {item['title']}")
    epic_updated = "\n".join(epic_lines)
    epic_path.write_text(epic_updated, encoding="utf-8")
    subprocess.check_call(
        ["gh", "issue", "edit", str(numbers["Epic"]), "-R", REPO, "--body-file", str(epic_path)]
    )

    # Add cross-references to Wave 3 bodies (blocked by Wave 2)
    block_map = {
        "W3-S301": ["W2-R202"],
        "W3-S302": ["W2-R201"],
        "W3-S303": ["W2-R204"],
        "W3-S304": ["W2-R203", "W2-R202"],
        "W3-S305": ["W2-R202"],
        "W3-S306": ["W2-R206", "W2-R202"],
        "W3-S307": ["W2-R208"],
        "W3-S308": [
            "W3-S301",
            "W3-S302",
            "W3-S303",
            "W3-S304",
            "W3-S305",
            "W3-S306",
            "W3-S307",
        ],
        "W3-S309": [
            "W3-S301",
            "W3-S302",
            "W3-S303",
            "W3-S304",
            "W3-S305",
            "W3-S306",
            "W3-S307",
            "W3-S308",
        ],
    }
    for wid, deps in block_map.items():
        if wid not in numbers:
            continue
        refs = "\n".join(
            f"- Blocked by #{numbers[d]} ({d})" for d in deps if d in numbers
        )
        path = BODIES_DIR / f"{wid}.md"
        body = path.read_text(encoding="utf-8")
        if "GitHub 依赖引用" not in body:
            body = body + "\n\n---\n\n### GitHub 依赖引用\n\n" + refs + f"\n\n- 父 Epic: #{numbers['Epic']}\n"
            path.write_text(body, encoding="utf-8")
            subprocess.check_call(
                ["gh", "issue", "edit", str(numbers[wid]), "-R", REPO, "--body-file", str(path)]
            )

    # W2 soft refs
    w2_refs = {
        "W2-R203": ["W2-R202"],
        "W2-R206": ["W2-R202"],
        "W2-R208": ["W2-R202", "W2-R204"],
    }
    for wid, deps in w2_refs.items():
        if wid not in numbers:
            continue
        refs = "\n".join(
            f"- Blocked by #{numbers[d]} ({d})" for d in deps if d in numbers
        )
        path = BODIES_DIR / f"{wid}.md"
        body = path.read_text(encoding="utf-8")
        if "GitHub 依赖引用" not in body:
            body = body + "\n\n---\n\n### GitHub 依赖引用\n\n" + refs + f"\n\n- 父 Epic: #{numbers['Epic']}\n"
            path.write_text(body, encoding="utf-8")
            subprocess.check_call(
                ["gh", "issue", "edit", str(numbers[wid]), "-R", REPO, "--body-file", str(path)]
            )

    out_path = BODIES_DIR / "created.json"
    out_path.write_text(json.dumps(numbers, indent=2), encoding="utf-8")
    print(f"Epic -> #{numbers['Epic']}", flush=True)
    print(json.dumps(numbers, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())