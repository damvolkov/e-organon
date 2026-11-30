"""tests/unit/e_organon/providers/drivers/video/ytdlp: the yt-dlp driver without the network — real json3 tracks into
cues (appended breaks dropped, lines joined), the site's description into a video (manual tracks but the live chat,
only the automatic `-orig`, only tracks with json3), a list refused, what yt-dlp raises translated at the border (its refusal of
an address outside its extractors, before any request), and a body that is not json3."""

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest

from e_organon.infra.errors import VideoError
from e_organon.ports.video import Cue, Track, TrackKind
from e_organon.providers.drivers.video.ytdlp import YtdlpDriver

if TYPE_CHECKING:
    from pytest_resources import Resources

INFO: dict[str, Any] = {
    "id": "rg_QySLK0FA",
    "webpage_url": "https://www.youtube.com/watch?v=rg_QySLK0FA",
    "title": "El tiempo no existe",
    "channel": "TEDx Talks",
    "upload_date": "20260302",
    "duration": 316,
    "language": "es",
    "subtitles": {
        "es": [{"ext": "vtt", "url": "m.vtt"}, {"ext": "json3", "url": "m-es.json3"}],
        "en": [{"ext": "srv3", "url": "m-en.srv3"}],
        "live_chat": [{"ext": "json3", "url": "chat.json3"}],
    },
    "automatic_captions": {
        "es-orig": [{"ext": "json3", "url": "a-es-orig.json3"}],
        "fr": [{"ext": "json3", "url": "a-fr.json3"}],
    },
}


@pytest.fixture
def driver() -> YtdlpDriver:
    return YtdlpDriver(extractors=("youtube", "youtube:tab"), runtime=None, timeout=timedelta(seconds=5))


def test_ytdlp_cues_of_a_recognition_track(resources: Resources) -> None:
    body = (resources.path / "golden" / "video" / "auto.json3").read_bytes()
    assert YtdlpDriver._captions_cues(body) == (
        Cue(start=7.24, end=13.8, text="Tengo algo que confesar"),
        Cue(start=10.72, end=15.92, text="que puede sonar extraño."),
        Cue(start=13.8, end=17.56, text="No es mi intención hacer daño."),
        Cue(start=15.92, end=18.68, text="No quiero escandalizar"),
    )


def test_ytdlp_cues_of_an_uploader_track_join_its_lines(resources: Resources) -> None:
    body = (resources.path / "golden" / "video" / "manual.json3").read_bytes()
    cues = YtdlpDriver._captions_cues(body)
    assert (len(cues), cues[0].text, cues[-1].text) == (
        5,
        "Transcriptor: Evelyn Aguirre Revisor: Toby Wakely",
        "No quiero escandalizar, pero no puedo aguantar.",
    )


def test_ytdlp_video_offers_manual_tracks_and_the_original_recognition() -> None:
    found = YtdlpDriver._read_video(INFO)
    assert found.tracks == (
        Track(kind=TrackKind.MANUAL, language="es", url="m-es.json3"),
        Track(kind=TrackKind.AUTO, language="es", url="a-es-orig.json3"),
    )
    assert (found.published, found.duration, found.channel, found.url) == (
        "2026-03-02",
        316.0,
        "TEDx Talks",
        INFO["webpage_url"],
    )


def test_ytdlp_video_without_date_language_or_captions() -> None:
    bare = {"id": "x", "duration": None}
    found = YtdlpDriver._read_video(bare)
    assert (found.title, found.published, found.language, found.duration, found.tracks) == ("x", "", "", 0.0, ())


def test_ytdlp_refuses_a_list() -> None:
    with pytest.raises(VideoError, match="playlist, not one video"):
        YtdlpDriver._read_video({"_type": "playlist", "webpage_url": "https://www.youtube.com/playlist?list=PL"})


async def test_ytdlp_captions_refuse_a_body_that_is_not_json3(
    driver: YtdlpDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(YtdlpDriver, "_captions_sync", lambda self, url: b"WEBVTT\n\n00:00.000 --> 00:01.000\nhola")
    with pytest.raises(VideoError, match="not json3"):
        await driver.captions(Track(kind=TrackKind.AUTO, language="es", url="a.vtt"))


async def test_ytdlp_read_refuses_the_generic_extractor(driver: YtdlpDriver) -> None:
    """No network: with the generic extractor out, a non-YouTube address is refused before any request."""
    with pytest.raises(VideoError, match="No suitable extractor"):
        await driver.read("http://127.0.0.1:9/secret")
