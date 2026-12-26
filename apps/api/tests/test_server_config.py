"""The server deployment files (infra/server, ADR-033) are checked before any deploy: a bad
app.env would make the API refuse to start in production, and a port that differs between
compose, nginx and deploy.sh would leave the site unreachable."""

import json
import re
from pathlib import Path

import pytest

from app.core.config import Settings

SERVER = Path(__file__).resolve().parents[3] / "infra" / "server"
pytestmark = pytest.mark.skipif(not SERVER.exists(), reason="infra/ absent (API image)")


def env_file(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            out[key.strip()] = value.strip()
    return out


def test_the_server_settings_pass_the_production_checks() -> None:
    values = env_file(SERVER / "app.env")
    assert values["ENVIRONMENT"] == "production" and values["STORAGE_BACKEND"] == "disk"
    secrets = {  # what deploy.sh generates on the server, and the GitHub secrets
        "DATABASE_URL": "postgresql+psycopg://pilao:0123456789abcdef@postgres:5432/pilao",
        "APP_SECRET_KEY": "a" * 64,
        "OPENROUTER_API_KEY": "sk-or-v1-test",
        "SMTP_PASSWORD": "x",
    }
    settings = Settings(_env_file=None, **{k.lower(): v for k, v in {**values, **secrets}.items()})  # type: ignore[arg-type]
    assert settings.production_problems() == []
    assert settings.api_public_url == settings.app_base_url + "/api"  # same origin: one cookie
    assert not any(k in values for k in ("OPENROUTER_API_KEY", "SMTP_PASSWORD", "APP_SECRET_KEY"))


def test_private_hosts_refused_in_production() -> None:
    values = env_file(SERVER / "app.env")
    secrets = {
        "DATABASE_URL": "postgresql+psycopg://pilao:0123456789abcdef@postgres:5432/pilao",
        "APP_SECRET_KEY": "a" * 64,
    }
    base = {k.lower(): v for k, v in {**values, **secrets}.items()}
    message = (
        "DCE_ROBOT_ALLOW_PRIVATE_HOSTS doit rester faux en production "
        "(le robot ne doit jamais joindre le réseau interne)."
    )
    risky = Settings(_env_file=None, **{**base, "dce_robot_allow_private_hosts": True})  # type: ignore[arg-type]
    assert message in risky.production_problems()
    risky = Settings(_env_file=None, **{**base, "company_mail_allow_private_hosts": True})  # type: ignore[arg-type]
    assert [p[:32] for p in risky.production_problems()] == ["COMPANY_MAIL_ALLOW_PRIVATE_HOSTS"]
    local = Settings(_env_file=None, **{**base, "environment": "local", "dce_robot_allow_private_hosts": True})  # type: ignore[arg-type]
    assert local.production_problems() == []
    assert Settings(_env_file=None).dce_robot_enabled is True  # type: ignore[call-arg]


def test_ports_agree_between_compose_nginx_and_the_deploy_check() -> None:
    compose = (SERVER / "docker-compose.yml").read_text(encoding="utf-8")
    nginx = (SERVER / "nginx-plesk.conf").read_text(encoding="utf-8")
    deploy = (SERVER / "deploy.sh").read_text(encoding="utf-8")
    api = re.search(r'"127\.0\.0\.1:(\d+):8000"', compose)
    web = re.search(r'"127\.0\.0\.1:(\d+):3000"', compose)
    assert api and web  # published on the loopback only
    assert f"proxy_pass http://127.0.0.1:{api[1]}/;" in nginx  # /api/ prefix stripped
    assert f"proxy_pass http://127.0.0.1:{web[1]};" in nginx
    assert f"http://127.0.0.1:{api[1]}/ready" in deploy and f"http://127.0.0.1:{web[1]}/" in deploy
    assert re.findall(r'"(\d+\.\d+\.\d+\.\d+:)?\d+:\d+"', compose) == ["127.0.0.1:", "127.0.0.1:"]


DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


def trusted_proxies() -> str:
    """The ``--forwarded-allow-ips`` the API image starts uvicorn with."""
    found = re.search(r"^CMD (\[.*\])$", DOCKERFILE.read_text(encoding="utf-8"), re.MULTILINE)
    assert found, "no CMD in the API Dockerfile"
    command: list[str] = json.loads(found.group(1))
    return command[command.index("--forwarded-allow-ips") + 1]


def test_a_client_cannot_choose_the_address_the_api_sees() -> None:
    """nginx appends the address it saw to whatever X-Forwarded-For the client sent: the API
    must take that last address, or the per-address lock and the audit log are the client's
    to choose."""
    from uvicorn.middleware.proxy_headers import _TrustedHosts

    trusted = _TrustedHosts(trusted_proxies())
    assert trusted.get_trusted_client_address("6.6.6.6, 203.0.113.7")[0] == "203.0.113.7"
    assert trusted.get_trusted_client_address("10.0.0.5, 203.0.113.7")[0] == "203.0.113.7"
    assert trusted.get_trusted_client_address("203.0.113.7")[0] == "203.0.113.7"
    # whatever network Docker gives the compose project, its gateway (nginx's way in) is trusted,
    # or every visitor would share one address and one lock
    for gateway in (
        "127.0.0.1",
        "172.17.0.1",
        "172.18.0.1",
        "172.31.0.1",
        "192.168.16.1",
        "10.0.0.1",
    ):
        assert gateway in trusted, gateway


def workers(compose: str) -> dict[str, list[str]]:
    """Each service that starts workers, with what each of them listens to."""
    found = re.findall(
        r"^  ([\w-]+):[^\n]*\n(?:    [^\n]*\n)*?    command: (\[.*app\.workers\.run.*\])",
        compose,
        re.MULTILINE,
    )
    return {name: json.loads(command)[3:] for name, command in found}


def test_every_queue_has_its_worker_on_the_server() -> None:
    """A queue nobody listens to would leave its work waiting for ever. Each worker started by
    app/workers/run.py also re-queues what is delayed (a busy site, a retry's wait)."""
    from app.workers.queue import BACKGROUND_QUEUE, DCE_QUEUE, LIBRARY_QUEUE

    deploy = (SERVER / "deploy.sh").read_text(encoding="utf-8")
    for path in (SERVER / "docker-compose.yml", SERVER.parent / "docker-compose.prod.yml"):
        # several at once for what people ask; what Pilao does by itself apart (ADR-089); a
        # company's DCE before the administration's
        assert workers(path.read_text(encoding="utf-8")) == {
            "worker": ["default", "default", "default", BACKGROUND_QUEUE],
            "worker-dce": [f"{DCE_QUEUE},{LIBRARY_QUEUE}"],
        }
    started = re.findall(
        r"^ *\./pilao\.sh up -d (?:--remove-orphans )?(api .*)$", deploy, re.MULTILINE
    )
    assert started == [
        "api worker worker-dce voice scheduler web",
        "api worker worker-dce $VOICE scheduler web",  # going back: only if that version has it
    ]


def test_every_service_of_ours_is_started_by_the_deploy() -> None:
    """A service left out of deploy.sh would keep the previous version, or never start."""
    compose = (SERVER / "docker-compose.yml").read_text(encoding="utf-8")
    deploy = (SERVER / "deploy.sh").read_text(encoding="utf-8")
    ours = set(re.findall(r"^  ([a-z-]+):[^\n]*\n    <<: \*app$", compose, re.MULTILINE)) | {"web"}
    assert {"api", "worker", "voice", "scheduler", "migrate"} <= ours
    started = re.search(r"up -d --remove-orphans ([a-z -]+)$", deploy, re.MULTILINE)
    assert started and set(started[1].split()) == ours - {"migrate"}  # run by itself, before
    assert env_file(SERVER / "app.env")["VOICE_API_URL"] == "http://api:8000"
