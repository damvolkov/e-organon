"""tests/support/video: a video site and an LLM of the tests' own — the site answers one canned video and its tracks'
cues, the LLM one canned summary; both record every ask."""

from typing import TYPE_CHECKING, Any, ClassVar, Self

from e_organon.ports.provider import Isolation, Locality, ProviderSpec, Workload
from e_organon.ports.video import Cue, Track, TrackKind, Video

if TYPE_CHECKING:
    from collections.abc import Mapping


class FakeVideo:
    """`video` for every address; `cues` by the track's url, none for a url it was not given. `read` and `asked` record
    the addresses and the tracks asked."""

    spec: ClassVar[ProviderSpec] = ProviderSpec("fake-video", Locality.REMOTE, Workload.IO_BOUND, Isolation.THREAD)

    def __init__(self, video: Video, cues: Mapping[str, tuple[Cue, ...]]) -> None:
        self.video, self.cues = video, cues
        self.read_urls: list[str] = []
        self.asked: list[Track] = []

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def health(self) -> bool:
        return True

    async def read(self, url: str) -> Video:
        self.read_urls.append(url)
        return self.video

    async def captions(self, track: Track) -> tuple[Cue, ...]:
        self.asked.append(track)
        return self.cues.get(track.url, ())


class FakeLLM:
    """Answers `answer` to every ask; `seen` records each as (system, prompt, schema)."""

    spec: ClassVar[ProviderSpec] = ProviderSpec("fake-llm", Locality.REMOTE, Workload.IO_BOUND, Isolation.LOOP)

    def __init__(self, answer: Mapping[str, Any]) -> None:
        self.answer = answer
        self.seen: list[tuple[str, str, Mapping[str, Any]]] = []

    @property
    def model(self) -> str:
        return "fake-model"

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def health(self) -> bool:
        return True

    async def structured(self, system: str, prompt: str, schema: Mapping[str, Any]) -> Any:
        self.seen.append((system, prompt, schema))
        return dict(self.answer)


def track(kind: TrackKind, language: str) -> Track:
    """A track whose url names it: `<kind>:<language>`."""
    return Track(kind=kind, language=language, url=f"{kind}:{language}")


def video(*tracks: Track, language: str = "es", duration: float = 316.0) -> Video:
    """A TEDx talk of five minutes, offering the tracks given."""
    return Video(
        id="rg_QySLK0FA",
        url="https://www.youtube.com/watch?v=rg_QySLK0FA",
        title="El tiempo no existe",
        channel="TEDx Talks",
        published="2026-03-02",
        duration=duration,
        language=language,
        tracks=tracks,
    )


CUES: tuple[Cue, ...] = (
    Cue(start=7.1, end=9.4, text="Tengo algo que confesar"),
    Cue(start=10.6, end=12.5, text="que puede sonar extraño."),
    Cue(start=75.0, end=77.0, text="Este fraude no resiste."),
)
SUMMARY: dict[str, Any] = {"summary": "El tiempo es una convención.", "points": ["El reloj mide", "El tiempo no"]}
