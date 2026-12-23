"""Local synthetic demo and isolated verification. Requires Python 3.12 and Compose v2."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["DB_ADMIN_PASSWORD", "DB_API_PASSWORD", "DB_WORKER_PASSWORD",
        "DB_READER_PASSWORD", "BOOTSTRAP_SECRET"]


def configure(path):
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
            for key in KEYS:
                print(f"{key}={secrets.token_hex(32)}", file=file)
    return dict(line.split("=", 1) for line in path.read_text().splitlines()
                if line and not line.startswith("#"))


def ready(url):
    http = build_opener(ProxyHandler({}))
    for _ in range(60):
        try:
            with http.open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (URLError, OSError):
            pass
        time.sleep(1)
    raise SystemExit(f"Not ready at {url}. Check Docker resources and ports.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["demo", "stop", "status", "test", "evaluate"])
    args = parser.parse_args()
    testing = args.action == "test"
    docker = shutil.which("docker")
    if not docker:
        desktop = Path(os.getenv("LOCALAPPDATA", "")) / "Programs/DockerDesktop/resources/bin/docker.exe"
        if os.name != "nt" or not desktop.is_file():
            raise SystemExit("Install Docker with Compose v2 and start the Linux engine.")
        docker = str(desktop)
    if (os.getenv("WSL_DISTRO_NAME") and docker.startswith("/mnt/")
            and docker.endswith("/DockerDesktop/resources/bin/docker")):
        # Docker Desktop's Windows shim can appear on PATH even when the distro
        # has no engine integration. Do not mix Windows and Linux project paths.
        raise SystemExit("Use a Linux Docker CLI with WSL integration, or run the "
                         "PowerShell wrapper from your Windows checkout. See docs/DEMO.md.")
    suffix = hashlib.sha256(str(ROOT).encode()).hexdigest()[:10]
    project = "traceops-check-" + secrets.token_hex(5) if testing else "traceops-demo-" + suffix
    envfile = ROOT / "tmp" / (project + ".env" if testing else "demo.env")
    if args.action in {"stop", "status", "evaluate"} and not envfile.exists():
        raise SystemExit("No demo configuration in this checkout.")
    config = configure(envfile)
    env = os.environ.copy()
    for key in KEYS:
        env.pop(key, None)
    ui = int(os.getenv("DEMO_UI_PORT", "18363" if testing else "18361"))
    subnet = os.getenv("DEMO_SUBNET", f"10.234.{int(project[-2:], 16)}.0/24")
    edge = os.getenv("DEMO_UI_SUBNET", f"10.235.{int(project[-2:], 16)}.0/24")
    env.update(DEMO_UI_PORT=str(ui), DEMO_SUBNET=subnet, DEMO_UI_SUBNET=edge)
    print(f"Compose project {project}", flush=True)

    def compose(*command):
        subprocess.run([docker, "compose", "--env-file", str(envfile.relative_to(ROOT)), "-p", project,
                        "-f", "infrastructure/community.yml", *command],
                       cwd=ROOT, check=True, env=env)

    if args.action == "stop":
        return compose("stop")
    if args.action == "status":
        return compose("ps", "-a")
    if args.action == "evaluate":
        ready(f"http://127.0.0.1:{ui}/api/v1/ready")
        compose("run", "--rm", "--no-deps", "evaluator", "python", "-m", "m5_run",
                "--smoke", "--repetitions", "1", "--campaign", "7dca6679-161e-400b-833c-80023f80eef7")
        return
    compose("build", "api", "ui")
    if testing:
        compose("build", "test", "browser")
    try:
        compose("up", "-d", "--no-build", "db", "redis", "api", "worker", "ui")
        url = f"http://127.0.0.1:{ui}/api/v1"
        ready(url + "/ready")
        ready(f"http://127.0.0.1:{ui}/")
        if testing:
            verify(compose)
        else:
            from scenario import investigate
            investigate(url, config["BOOTSTRAP_SECRET"], ROOT / "tmp")
            print(f"Open http://127.0.0.1:{ui}/ and use BOOTSTRAP_SECRET from tmp/demo.env")
    finally:
        if testing:
            compose("stop")


CHECKS = ("recovery_checks", "m2_checks", "m3_checks", "m4_checks", "m5_checks",
          "m5_remediation_checks", "r1_checks", "r2_checks", "m6_checks",
          "m6_second_checks", "m6_integrity_checks", "browser_setup")


def verify(compose):
    def run(*command):
        compose("run", "--rm", "--no-deps", "test", "python", "-m", *command)

    print("Running python", flush=True)
    run("pytest", "-q", "-p", "no:cacheprovider", "tests", "/evaluator/tests")
    compose("stop", "worker")
    for suite in CHECKS:
        print(f"Running {suite}", flush=True)
        run("pytest", "-q", "-p", "no:cacheprovider", f"tests/{suite}.py")
    print("Running seed", flush=True)
    compose("start", "worker")
    run("tests.m3_seed")
    run("tests.remediation.reset_rate_window")
    print("Running chromium", flush=True)
    compose("run", "--rm", "--no-deps", "browser", "npm", "run", "test:e2e")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
