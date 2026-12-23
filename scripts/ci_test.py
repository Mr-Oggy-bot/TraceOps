"""Single packaged run on an idle, disposable Linux VM with a local Docker daemon."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

from community import CHECKS, ROOT

SUITES = ("python", *CHECKS, "chromium")
# Print fixed labels and result counters only. Raw test output can contain credentials.
COUNTER = re.compile(r"\b\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed|subtests passed|did not run)\b")


def summarize(lines):
    results = {name: [] for name in SUITES}
    stage = "build/start"
    for line in lines:
        line = line.strip()
        # A container can finish without a trailing newline before our marker.
        _, marker, name = line.rpartition("Running ")
        if marker and name in (*SUITES, "seed"):
            stage = name
        elif stage in results and (re.match(r"^\d+ \w+.* in [\d.]+s", line)
                                   or stage == "chromium" and re.match(r"^\d+ \w+", line)):
            results[stage].extend(COUNTER.findall(line))
    return stage, results


def summary(log, reason, elapsed):
    with log.open(errors="replace") as stream:
        stage, results = summarize(stream)
    complete = all(any(re.fullmatch(r"[1-9]\d* passed", c) for c in counts)
                   and all(c.endswith(" passed") for c in counts) for counts in results.values())
    if not complete and not reason:
        reason = "missing or non-passing suite results"
    lines = ["## Packaged verification", "", f"Outcome — {reason or 'PASS'}",
             f"Last stage — {stage}, elapsed {elapsed}s", "", "| Suite | Result |", "|---|---|"]
    for name, counts in results.items():
        lines.append(f"| {name} | {', '.join(counts) or 'no result'} |")
    for label, suites in (("Python", SUITES[:-1]), ("Chromium", SUITES[-1:])):
        total = sum(int(c.split()[0]) for name in suites for c in results[name]
                    if re.fullmatch(r"\d+ passed", c))
        lines.append(f"| {label} passes | {total} |")
    report = "\n".join(lines) + "\n"
    print(report, flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(report)
    return int(bool(reason))


def resources():
    mem = Path("/proc/meminfo").read_text()
    available = int(re.search(r"MemAvailable:\s+(\d+)", mem)[1]) // 1024
    free = shutil.disk_usage(ROOT).free >> 20
    return available, free


def docker_idle():
    try:
        return sp.check_output(["docker", "ps", "-q"], timeout=15) == b""
    except (sp.SubprocessError, OSError):
        return None


def stop_project(env):
    # The preflight requires an empty checkout, including ignored paths.
    for path in (ROOT / "tmp").glob("traceops-check-*.env"):
        if re.fullmatch(r"traceops-check-[a-f0-9]{10}", path.stem):
            sp.run(["docker", "compose", "--env-file", str(path), "-p", path.stem,
                    "-f", "infrastructure/community.yml", "stop"], cwd=ROOT, env=env,
                   stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=60, check=True)


def run(log):
    if any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT")):
        return "requires the local default Docker engine"
    if sp.check_output(["git", "status", "--porcelain", "--ignored"], cwd=ROOT):
        return "requires a fresh checkout without ignored files"
    memory, disk = resources()
    print(f"Preflight available {memory} MiB, disk {disk} MiB", flush=True)
    if memory < 3072 or disk < 10240:
        return "requires 3072 MiB available, 10 GiB free disk and an idle Docker engine"
    if sp.check_output(["docker", "context", "show"], timeout=15).strip() != b"default" or docker_idle() is not True:
        return "requires an idle Docker engine in the default context"
    env = dict(PATH=os.environ["PATH"], HOME=os.environ["HOME"], CI="true",
               COMPOSE_PARALLEL_LIMIT="1", NO_COLOR="1", PYTHONUNBUFFERED="1")
    with log.open("wb") as stream:
        child = sp.Popen(["python3", "scripts/community.py", "test"], cwd=ROOT, env=env,
                         stdout=stream, stderr=sp.STDOUT, start_new_session=True)
        low = 0
        deadline = time.monotonic() + 35 * 60
        try:
            while child.poll() is None:
                memory, disk = resources()
                healthy = docker_idle() is not None
                print(f"Available {memory} MiB, disk {disk} MiB, Docker responsive {healthy}", flush=True)
                low = low + 1 if memory < 700 or disk < 1024 or not healthy else 0
                if low >= 3 or time.monotonic() >= deadline:
                    return "stopped by resource guard" if low >= 3 else "35 minute timeout"
                try:
                    child.wait(timeout=5)
                except sp.TimeoutExpired:
                    pass
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=10)
                except sp.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
            if child.returncode or docker_idle() is not True:
                stop_project(env)
    if child.returncode:
        return f"command exited {child.returncode}"
    if docker_idle() is not True:
        return "Docker did not return to idle"
    return ""


def main():
    start = time.monotonic()
    with tempfile.NamedTemporaryFile(prefix="traceops-", suffix=".log", delete=False) as file:
        log = Path(file.name)
    print(f"Private diagnostic log on disposable runner {log}", flush=True)
    try:
        reason = run(log)
    except (sp.SubprocessError, OSError) as error:
        reason = f"runner failure ({type(error).__name__})"
    return summary(log, reason, int(time.monotonic() - start))


if __name__ == "__main__":
    sys.exit(main())
