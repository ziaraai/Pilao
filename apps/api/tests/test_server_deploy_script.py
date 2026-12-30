"""deploy.sh run for real, against a pretend server: `pilao.sh`, `docker` and `curl` are small
scripts that write down what they are asked and answer as the server would."""

import os
import subprocess
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[3] / "infra" / "server"
pytestmark = pytest.mark.skipif(not SERVER.exists(), reason="infra/ absent (API image)")
DAMAGED = (
    "Bad file format reading the append only file appendonly.aof.1.incr.aof: make a backup of"
    " your AOF file, then use ./redis-check-aof --fix <filename.manifest>"
)

PILAO = r"""#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "$*" >> calls.log
case "$*" in
  "exec -T redis redis-cli ping") [ -f queue.up ] && echo PONG || exit 1 ;;
  "logs --no-log-prefix --tail 40 redis") cat queue.log ;;
  "pull --quiet api web")
    left=$(cat pull.missing 2>/dev/null || echo 0)
    if [ "$left" -gt 0 ]; then echo $((left - 1)) > pull.missing; echo "not found" >&2; exit 1; fi ;;
  run*redis*)
    script=${@: -1}
    PATH="$PWD/redis-bin:$PATH" sh -c "${script//\/data/$PWD/data}" && touch queue.repaired ;;
  "up -d redis") if [ -f queue.repaired ]; then touch queue.up; fi ;;
  "up -d --remove-orphans api"*) grep API release.env >> started.log ;;
esac
"""


class Server:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.bin = home / "bin"
        for folder in (self.bin, home / "redis-bin", home / "data" / "appendonlydir"):
            folder.mkdir(parents=True)
        (home / "deploy.sh").write_text((SERVER / "deploy.sh").read_text(encoding="utf-8"))
        (home / "docker-compose.yml").write_text("services: {}\n")
        (home / "queue.log").write_text("Ready to accept connections\n")
        self.script(home / "pilao.sh", PILAO)
        self.script(self.bin / "docker", "#!/bin/sh\nexit 0\n")
        self.script(self.bin / "sleep", "#!/bin/sh\nexit 0\n")
        self.answers(True)
        self.script(
            home / "redis-bin" / "redis-check-aof",
            '#!/bin/sh\nread yes\necho "$@ $yes" >> ../../calls.log\necho mended > '
            "appendonly.aof.1.incr.aof\n",
        )
        (home / "data" / "appendonlydir" / "appendonly.aof.1.incr.aof").write_text("broken")

    @staticmethod
    def script(path: Path, text: str) -> None:
        path.write_text(text)
        path.chmod(0o755)

    def answers(self, yes: bool) -> None:
        self.script(self.bin / "curl", f"#!/bin/sh\nexit {0 if yes else 7}\n")

    def deploy(self, version: str) -> subprocess.CompletedProcess[str]:
        env = os.environ | {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "PILAO_HEALTH_TRIES": "2",
            "PILAO_QUEUE_TRIES": "2",
        }
        return subprocess.run(
            ["bash", str(self.home / "deploy.sh"), f"api:{version}", f"web:{version}"],
            env=env,
            input="",
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def read(self, name: str) -> str:
        path = self.home / name
        return path.read_text() if path.exists() else ""


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_a_new_version_is_put_in_service(server: Server) -> None:
    (server.home / "queue.up").touch()
    done = server.deploy("1")
    assert done.returncode == 0, done.stderr
    assert "deployed: api:1" in done.stdout
    assert "check-aof" not in server.read("calls.log")


def test_a_failed_try_is_never_the_version_one_goes_back_to(server: Server) -> None:
    """Seen on 2026-12-30: the first try stopped at the images, the second did not answer, and
    « the previous version » was the first try, not the one that worked."""
    (server.home / "queue.up").touch()
    assert server.deploy("1").returncode == 0
    (server.home / "pull.missing").write_text("99")
    assert server.deploy("2").returncode == 1
    (server.home / "pull.missing").write_text("0")
    server.answers(False)
    assert server.deploy("3").returncode == 1
    assert "PILAO_API_IMAGE=api:1" in server.read("release.env")
    assert server.read("started.log").split()[-1] == "PILAO_API_IMAGE=api:1"


def test_an_image_not_yet_served_by_the_registry_is_asked_again(server: Server) -> None:
    (server.home / "queue.up").touch()
    (server.home / "pull.missing").write_text("2")
    assert server.deploy("1").returncode == 0
    (server.home / "pull.missing").write_text("99")
    done = server.deploy("2")
    assert done.returncode == 1
    assert "PILAO_API_IMAGE=api:1" in server.read("release.env")  # nothing was changed


def test_a_damaged_queue_file_is_copied_then_mended(server: Server) -> None:
    (server.home / "queue.log").write_text(DAMAGED + "\n")
    done = server.deploy("1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Bad file format" in done.stdout
    data = server.home / "data"
    [copy] = [p for p in data.iterdir() if p.name.startswith("damaged-")]
    assert (copy / "appendonly.aof.1.incr.aof").read_text() == "broken"
    assert (data / "appendonlydir" / "appendonly.aof.1.incr.aof").read_text() == "mended\n"
    calls = server.read("calls.log")
    assert calls.index("stop redis") < calls.index("--fix appendonly.aof.manifest y")


@pytest.mark.parametrize("reason", ["No space left on device", "Permission denied"])
def test_any_other_reason_is_said_and_nothing_is_touched(server: Server, reason: str) -> None:
    (server.home / "queue.log").write_text(f"Can't open the append-only file: {reason}\n")
    done = server.deploy("1")
    assert done.returncode == 1
    assert reason in done.stdout
    calls = server.read("calls.log")
    assert (
        "stop redis" not in calls and "migrate" not in calls and "api" not in calls.split("\n")[1:]
    )
    assert (server.home / "data/appendonlydir/appendonly.aof.1.incr.aof").read_text() == "broken"
