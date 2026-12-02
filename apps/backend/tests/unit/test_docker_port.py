"""The Docker install answers on the port the documents name.

The compose file once published port 3002 while the container listened on
3000, so ``docker compose up`` gave an app that did not answer.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[4]


def _text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_the_compose_file_publishes_the_port_the_container_listens_on() -> None:
    listens = re.search(
        r'^FRONTEND_PORT="(\d+)"$', _text("docker/start.sh"), re.MULTILINE
    )
    assert listens, "docker/start.sh no longer says which port the app listens on"
    port = listens.group(1)

    compose = _text("docker-compose.yml")
    published = re.search(
        r'"\$\{BIND_ADDRESS:-[\d.]+\}:\$\{PORT:-(\d+)\}:(\d+)"', compose
    )
    assert published, "the compose file no longer publishes a port"
    host_default, container = published.groups()

    assert container == port
    # The address the documents give for a Docker install.
    assert host_default == port == "3000"
    assert (
        f"FRONTEND_BASE_URL=${{FRONTEND_BASE_URL:-http://localhost:{port}}}" in compose
    )
    assert f"EXPOSE {port}" in _text("Dockerfile")
    assert "publishes only port 3000" in _text("SETUP.md")
