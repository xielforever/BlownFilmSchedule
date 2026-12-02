"""Create missing W2-R201 issue (parser skipped first ### block)."""
from pathlib import Path
import re
import subprocess

import create_wave_issues as c

REPO = "xielforever/BlownFilmSchedule"
text = Path("docs/github-issues-wave2-wave3.md").read_text(encoding="utf-8")
w2 = c.extract_section(text, c.WAVE2_START, c.WAVE3_START)
# First issue: from start until \n### W2-R202
m = re.search(r"\n### W2-R202", w2)
block = w2[: m.start()] if m else w2
block = re.sub(r"^### W2-R201[^\n]*\n", "", block)
title_m = re.search(r"\*\*标题\*\*:\s*`([^`]+)`", block)
labels_m = re.search(r"\*\*标签\*\*:\s*`([^`]+)`", block)
body_m = re.search(r"\*\*正文\*\*:\s*\n\n(.*)", block, re.DOTALL)
title = title_m.group(1)
labels = [x.strip() for x in labels_m.group(1).split(",")]
body = body_m.group(1).strip()
body = re.split(r"\n---\n", body)[0].strip()

path = Path(".github/issue-bodies/W2-R201.md")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(body, encoding="utf-8")

cmd = [
    "gh",
    "issue",
    "create",
    "-R",
    REPO,
    "--title",
    title,
    "--body-file",
    str(path),
    "--milestone",
    "Wave 2 — Domain Model / Schema",
]
for lb in labels:
    cmd.extend(["--label", lb])
out = subprocess.check_output(cmd, text=True).strip()
num = int(out.rsplit("/", 1)[-1])
body2 = body + f"\n\n---\n\n### GitHub 依赖引用\n\n- 父 Epic: #2\n"
path.write_text(body2, encoding="utf-8")
subprocess.check_call(["gh", "issue", "edit", str(num), "-R", REPO, "--body-file", str(path)])
print(num)