"""ports/video: a video on a site — what it is, the caption tracks it offers, and the cues of one of them."""

from enum import StrEnum, auto
from typing import Protocol, runtime_checkable

import msgspec

from e_organon.ports.provider import Provider


##### VALUES #####
class TrackKind(StrEnum):
    """Who wrote a caption track: the uploader (`MANUAL`), or the site's speech recognition on the original audio
    (`AUTO`)."""

    MANUAL = auto()
    AUTO = auto()


class Track(msgspec.Struct, frozen=True, kw_only=True):
    """One caption track: who wrote it, its language as the site tags it, and where its cues are read from."""

    kind: TrackKind
    language: str
    url: str


class Cue(msgspec.Struct, frozen=True, kw_only=True):
    """One caption: its span in seconds and its text, on one line."""

    start: float
    end: float
    text: str


class Video(msgspec.Struct, frozen=True, kw_only=True):
    """A video as its site describes it: `language` is the one the site declares for its audio, empty where it declares
    none; `published` is `YYYY-MM-DD`, empty when unknown; `tracks` every caption track it offers."""

    id: str
    url: str
    title: str
    channel: str
    published: str
    duration: float
    language: str
    tracks: tuple[Track, ...]


##### PORT #####
@runtime_checkable
class VideoPort(Provider, Protocol):
    """Reads a video site: `read` answers what a video is and the tracks it offers, nothing downloaded; `captions` reads
    one track's cues in order."""

    async def read(self, url: str) -> Video: ...

    async def captions(self, track: Track) -> tuple[Cue, ...]: ...
