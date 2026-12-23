"""Check local inline Markdown links and images against tracked paths, including case."""
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parents[1]
tracked = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0"))
errors = []
count = 0
for name in sorted(tracked):
    if not name.endswith(".md"):
        continue
    doc = root / name
    fenced = False
    for number, line in enumerate(doc.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.lstrip().startswith(chr(96) * 3):
            fenced = not fenced
        if fenced:
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", line):
            link = urlsplit(target)
            if link.scheme or link.netloc or not link.path:
                continue
            count += 1
            path = unquote(link.path)
            parent = root if path.startswith("/") else doc.parent
            try:
                relative = (parent / path.lstrip("/")).resolve().relative_to(root).as_posix()
            except ValueError:
                relative = ""
            if not relative or relative not in tracked and not any(
                item.startswith(relative + "/") for item in tracked
            ):
                errors.append(f"{name}:{number} missing {target}")
print(f"{count} local links checked, {len(errors)} broken")
if errors:
    raise SystemExit("\n".join(errors))
