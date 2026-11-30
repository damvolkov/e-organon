"""tests/unit/e_organon/mcp/tools/video: video/digest as an agent meets it — the summary and the Markdown's path back
where the LLM is on."""

from typing import TYPE_CHECKING

from support.mcp import call

if TYPE_CHECKING:
    from pathlib import Path

    from support.mcp import Connect
    from support.video import FakeLLM


async def test_video_digest_answers_the_summary_and_the_path(
    vault: Path, llm_on: FakeLLM, connect: Connect, ana_key: dict[str, str]
) -> None:
    out = await call(connect, "video_digest", {"url": "https://youtu.be/rg_QySLK0FA"}, ana_key)
    assert (out["source"], out["summary"], out["path"].endswith(".md")) == (
        "manual",
        "El tiempo es una convención.",
        True,
    )
    assert len(llm_on.seen) == 1
