"""providers/drivers/video/ytdlp: a video site read through yt-dlp — what a video is, its caption tracks, their cues.

yt-dlp runs in this process, but the work happens on the site: a driver. It is synchronous, so every call runs on a
worker thread, a `YoutubeDL` of its own each time — nothing is shared between threads. Only the extractors the settings
name may answer: the generic one would follow any address, the host's own included. A watch address inside a playlist
is read as its one video; an address that is only a list is refused. Of the automatic tracks only the `-orig` one is
the site's recognition of the audio — the rest are its machine translations of it — so it alone is offered. A track's
cues are the json3 the site serves, its timed events joined into one line each. What yt-dlp refuses is a `VideoError`
with its own words."""

from typing import TYPE_CHECKING, Any, ClassVar, Final, Self

import anyio
import msgspec
import yt_dlp
from yt_dlp import version as ytdlp_version
from yt_dlp.utils import YoutubeDLError

from e_organon.infra.errors import VideoError
from e_organon.infra.logger import logger
from e_organon.ports.provider import Isolation, Locality, ProviderSpec, Workload
from e_organon.ports.video import Cue, Track, TrackKind, Video

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import timedelta

### the site's tags: the suffix of the automatic track heard from the audio, and the format the cues are read in.
ORIGINAL: Final = "-orig"
JSON3: Final = "json3"
### a manual "track" that is not captions: the replay of a live stream's chat.
CHAT: Final = "live_chat"


##### WIRE #####
class Json3Seg(msgspec.Struct, frozen=True):
    utf8: str = ""


class Json3Event(msgspec.Struct, frozen=True):
    """One timed event; `aAppend` marks a line break appended to the previous one, no words of its own."""

    tStartMs: int = 0  # noqa: N815 — the site's own field names
    dDurationMs: int = 0  # noqa: N815
    aAppend: int = 0  # noqa: N815
    segs: tuple[Json3Seg, ...] = ()


class Json3(msgspec.Struct, frozen=True):
    events: tuple[Json3Event, ...] = ()


##### DRIVER #####
class YtdlpDriver:
    """A video site behind `VideoPort`, through yt-dlp on worker threads."""

    spec: ClassVar[ProviderSpec] = ProviderSpec("ytdlp", Locality.REMOTE, Workload.IO_BOUND, Isolation.THREAD)

    __slots__ = ("_options",)

    def __init__(self, *, extractors: tuple[str, ...], runtime: str | None, timeout: timedelta) -> None:
        self._options: Mapping[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            ### no format is ever downloaded: a video whose streams the site withholds (SABR) still has its captions,
            ### and yt-dlp would refuse it as "not available" on the format choice alone (5KJdOnk3vcE, 2026-11-25).
            "ignore_no_formats_error": True,
            "noplaylist": True,
            "extract_flat": "in_playlist",
            "allowed_extractors": list(extractors),
            "socket_timeout": timeout.total_seconds(),
            "logger": logger,
            **({"js_runtimes": {runtime: {}}} if runtime else {}),
        }

    ##### PRIVATE #####

    @staticmethod
    def _read_url(formats: list[dict[str, Any]]) -> str | None:
        """The json3 rendition of a track, where the site serves one."""
        return next((each["url"] for each in formats if each.get("ext") == JSON3 and each.get("url")), None)

    @classmethod
    def _read_tracks(cls, info: Mapping[str, Any]) -> tuple[Track, ...]:
        """Every manual track, then the automatic one heard from the audio — each that has a json3 rendition."""
        manual = (
            (TrackKind.MANUAL, language, formats)
            for language, formats in (info.get("subtitles") or {}).items()
            if language != CHAT
        )
        auto = (
            (TrackKind.AUTO, language.removesuffix(ORIGINAL), formats)
            for language, formats in (info.get("automatic_captions") or {}).items()
            if language.endswith(ORIGINAL)
        )
        return tuple(
            Track(kind=kind, language=language, url=url)
            for kind, language, formats in (*manual, *auto)
            if (url := cls._read_url(formats))
        )

    @classmethod
    def _read_video(cls, info: Mapping[str, Any]) -> Video:
        """The site's description of one video; a list is not one."""
        match info.get("_type", "video"):
            case "video":
                day = info.get("upload_date") or ""
                return Video(
                    id=info["id"],
                    url=info.get("webpage_url") or info["id"],
                    title=info.get("title") or info["id"],
                    channel=info.get("channel") or info.get("uploader") or "",
                    published=f"{day[:4]}-{day[4:6]}-{day[6:]}" if len(day) == 8 else "",  # noqa: PLR2004 — YYYYMMDD
                    duration=float(info.get("duration") or 0.0),
                    language=info.get("language") or "",
                    tracks=cls._read_tracks(info),
                )
            case kind:
                msg = f"{info.get('webpage_url', '')} is a {kind}, not one video"
                raise VideoError(msg)

    def _read_sync(self, url: str) -> Mapping[str, Any]:
        with yt_dlp.YoutubeDL(dict(self._options)) as ydl:
            return ydl.sanitize_info(ydl.extract_info(url, download=False))

    def _captions_sync(self, url: str) -> bytes:
        with yt_dlp.YoutubeDL(dict(self._options)) as ydl, ydl.urlopen(url) as answer:
            return answer.read()

    @staticmethod
    def _captions_cues(body: bytes) -> tuple[Cue, ...]:
        """The json3 events as cues: the appended line breaks dropped, each event's segments one line."""
        events = msgspec.json.decode(body, type=Json3).events
        lines = (
            (each, " ".join("".join(seg.utf8 for seg in each.segs).split()))
            for each in events
            if not each.aAppend and each.segs
        )
        return tuple(
            Cue(start=each.tStartMs / 1000, end=(each.tStartMs + each.dDurationMs) / 1000, text=text)
            for each, text in lines
            if text
        )

    ############################################################

    ##### PUBLIC #####

    async def __aenter__(self) -> Self:
        """Nothing to open: every call makes its own client."""
        logger.info("ytdlp opened", extractors=self._options["allowed_extractors"], version=ytdlp_version.__version__)
        return self

    async def __aexit__(self, *exc: object) -> None:
        logger.info("ytdlp closed")

    async def health(self) -> bool:
        """The library is in process; the site is asked only by a call."""
        return True

    async def read(self, url: str) -> Video:
        """What the video at `url` is and the caption tracks it offers, nothing downloaded."""
        try:
            info = await anyio.to_thread.run_sync(self._read_sync, url)
        except YoutubeDLError as error:
            raise VideoError(str(error)) from error
        return self._read_video(info)

    async def captions(self, track: Track) -> tuple[Cue, ...]:
        """The cues of one track, in order."""
        try:
            body = await anyio.to_thread.run_sync(self._captions_sync, track.url)
        except YoutubeDLError as error:
            raise VideoError(str(error)) from error
        try:
            return self._captions_cues(body)
        except msgspec.DecodeError as error:
            msg = f"the {track.kind} {track.language} track is not json3"
            raise VideoError(msg) from error
