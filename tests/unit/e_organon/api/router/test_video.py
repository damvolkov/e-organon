"""tests/unit/e_organon/api/router/video: video/digest over REST — no route until the LLM is on, then an address answers
the summary, who wrote the transcript and where the Markdown was kept."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from litestar.testing import TestClient

    from support.video import FakeLLM

URL = "https://youtu.be/rg_QySLK0FA"


def test_digest_is_no_route_until_the_llm_is_on(vault: Path, client: TestClient, ana_key: dict[str, str]) -> None:
    response = client.post("/video/digest", json={"url": URL}, headers=ana_key)
    assert response.status_code == 404


def test_digest_answers_the_summary_and_keeps_the_markdown(
    vault: Path, llm_on: FakeLLM, client: TestClient, ana_key: dict[str, str]
) -> None:
    response = client.post("/video/digest", json={"url": URL}, headers=ana_key)
    out = response.json()
    assert response.status_code == 200
    assert (out["source"], out["cues"], out["model"], out["points"]) == (
        "manual",
        3,
        "fake-model",
        ["El reloj mide", "El tiempo no"],
    )
    assert out["path"].startswith(str(vault / "outbox"))
    assert len(llm_on.seen) == 1


def test_digest_refuses_an_address_too_short(
    vault: Path, llm_on: FakeLLM, client: TestClient, ana_key: dict[str, str]
) -> None:
    response = client.post("/video/digest", json={"url": "x"}, headers=ana_key)
    assert (response.status_code, llm_on.seen) == (400, [])
