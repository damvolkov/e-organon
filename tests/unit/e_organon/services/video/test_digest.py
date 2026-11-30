"""tests/unit/e_organon/services/video/digest: video/digest over a faked site and LLM — the steps in order, the track
chosen (the uploader's before the site's recognition, in the audio's language from the caller, the site or what it
heard), the whole transcript handed to the LLM under the bank's prompt and schema, the Markdown kept with what wrote it,
and the refusals: too long before any caption, no captions in the language, an empty track."""

from datetime import timedelta
from typing import TYPE_CHECKING

import anyio
import pytest

from e_organon.engines.artifact import ArtifactEngine
from e_organon.models.error import NoCaptionsError, VideoTooLongError
from e_organon.models.flow import Done, Failed, Step
from e_organon.models.video import DIGEST_SCHEMA, DIGEST_VERSION, DigestIn, DigestPrompt
from e_organon.ports.video import TrackKind
from e_organon.services.video.digest import STEPS, DigestVideoService
from support.video import CUES, SUMMARY, FakeLLM, FakeVideo, track, video

if TYPE_CHECKING:
    from pathlib import Path

    from e_organon.ports.video import Video

URL = "https://youtu.be/rg_QySLK0FA"
MANUAL, AUTO = track(TrackKind.MANUAL, "es-ES"), track(TrackKind.AUTO, "es")


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM(SUMMARY)


def _tool(site: Video, llm: FakeLLM, outbox: Path) -> tuple[DigestVideoService, FakeVideo]:
    fake = FakeVideo(site, {MANUAL.url: CUES, AUTO.url: CUES[:2], "auto:en": CUES})
    tool = DigestVideoService(
        fake, llm, ArtifactEngine(outbox), limit=timedelta(hours=4), paragraph=timedelta(minutes=1)
    )
    return tool, fake


async def test_digest_the_five_steps_then_the_answer(llm: FakeLLM, tmp_path: Path) -> None:
    tool, _ = _tool(video(AUTO, MANUAL), llm, tmp_path)
    events = [event async for event in tool.events(DigestIn(url=URL))]
    assert [event.name for event in events if isinstance(event, Step)] == list(STEPS)
    assert (len(STEPS), isinstance(events[-1], Done)) == (5, True)


async def test_digest_prefers_the_uploader_track_over_the_recognition(llm: FakeLLM, tmp_path: Path) -> None:
    tool, fake = _tool(video(AUTO, MANUAL), llm, tmp_path)
    out = await tool.run(DigestIn(url=URL))
    assert (fake.read_urls, fake.asked) == ([URL], [MANUAL])
    assert (out.source, out.language, out.cues) == (TrackKind.MANUAL, "es-ES", 3)


async def test_digest_falls_back_to_the_recognition_without_an_uploader_track(llm: FakeLLM, tmp_path: Path) -> None:
    tool, fake = _tool(video(AUTO, track(TrackKind.MANUAL, "en")), llm, tmp_path)
    out = await tool.run(DigestIn(url=URL))
    assert (fake.asked, out.source, out.cues) == ([AUTO], TrackKind.AUTO, 2)


async def test_digest_takes_the_language_the_recognition_heard_when_the_site_declares_none(
    llm: FakeLLM, tmp_path: Path
) -> None:
    english = track(TrackKind.AUTO, "en")
    tool, fake = _tool(video(english, MANUAL, language=""), llm, tmp_path)
    out = await tool.run(DigestIn(url=URL))
    assert (fake.asked, out.language) == ([english], "en")


async def test_digest_takes_the_caller_language_over_the_site(llm: FakeLLM, tmp_path: Path) -> None:
    english = track(TrackKind.AUTO, "en")
    tool, fake = _tool(video(english, MANUAL, language="es"), llm, tmp_path)
    await tool.run(DigestIn(url=URL, language="en"))
    ((_, prompt, _),) = llm.seen
    assert (fake.asked, prompt.splitlines()[0]) == ([english], "Language: en")


async def test_digest_hands_the_whole_transcript_under_the_bank(llm: FakeLLM, tmp_path: Path) -> None:
    tool, _ = _tool(video(MANUAL), llm, tmp_path)
    out = await tool.run(DigestIn(url=URL))
    ((system, prompt, schema),) = llm.seen
    assert (system, schema) == (DigestPrompt.SYSTEM, DIGEST_SCHEMA)
    assert prompt.startswith("Language: es\nTitle: El tiempo no existe\nChannel: TEDx Talks\n")
    assert prompt.endswith("Tengo algo que confesar que puede sonar extraño. Este fraude no resiste.")
    assert (out.summary, out.points, out.model, out.prompt) == (
        SUMMARY["summary"],
        SUMMARY["points"],
        "fake-model",
        DIGEST_VERSION,
    )


async def test_digest_keeps_the_markdown_whole(llm: FakeLLM, tmp_path: Path) -> None:
    tool, _ = _tool(video(MANUAL), llm, tmp_path)
    out = await tool.run(DigestIn(url=URL))
    markdown = (await anyio.Path(out.path).read_bytes()).decode()
    assert markdown.startswith("# El tiempo no existe\n")
    assert "- duration: 00:05:16\n" in markdown
    assert "- transcript: manual captions, 3 cues\n" in markdown
    assert f"- summary: fake-model, prompt {DIGEST_VERSION}\n" in markdown
    assert "## Summary\n\nEl tiempo es una convención.\n" in markdown
    assert "- El reloj mide\n- El tiempo no\n" in markdown
    assert (
        "**[00:00:07](https://www.youtube.com/watch?v=rg_QySLK0FA&t=7s)** "
        "Tengo algo que confesar que puede sonar extraño.\n"
    ) in markdown
    assert "**[00:01:15](https://www.youtube.com/watch?v=rg_QySLK0FA&t=75s)** Este fraude no resiste.\n" in markdown
    assert out.path.endswith(".md")


async def test_digest_refuses_a_video_too_long_before_any_caption(llm: FakeLLM, tmp_path: Path) -> None:
    tool, fake = _tool(video(MANUAL, duration=4 * 3600 + 1.0), llm, tmp_path)
    events = [event async for event in tool.events(DigestIn(url=URL))]
    assert isinstance(events[-1], Failed)
    assert (events[-1].kind, fake.asked, llm.seen) == (VideoTooLongError.__name__, [], [])


async def test_digest_refuses_a_video_without_captions_in_its_language(llm: FakeLLM, tmp_path: Path) -> None:
    tool, fake = _tool(video(track(TrackKind.MANUAL, "en")), llm, tmp_path)
    events = [event async for event in tool.events(DigestIn(url=URL))]
    assert isinstance(events[-1], Failed)
    assert (events[-1].kind, fake.asked) == (NoCaptionsError.__name__, [])


async def test_digest_refuses_a_video_without_any_track(llm: FakeLLM, tmp_path: Path) -> None:
    tool, _ = _tool(video(language=""), llm, tmp_path)
    events = [event async for event in tool.events(DigestIn(url=URL))]
    assert isinstance(events[-1], Failed)
    assert events[-1].kind == NoCaptionsError.__name__


async def test_digest_refuses_an_empty_track_before_the_llm(llm: FakeLLM, tmp_path: Path) -> None:
    hollow = track(TrackKind.MANUAL, "es")
    tool, _ = _tool(video(hollow), llm, tmp_path)
    events = [event async for event in tool.events(DigestIn(url=URL))]
    assert isinstance(events[-1], Failed)
    assert (events[-1].kind, llm.seen) == (NoCaptionsError.__name__, [])
