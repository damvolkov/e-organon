"""e_organon.services.video.digest: video/digest — one video's address into a Markdown that holds its whole transcript
and a summary of it by the LLM.

No audio is downloaded and no GPU is asked: the transcript is the video's own captions. The uploader's track in the
audio's language comes first; the site's recognition of the audio (`-orig`) second — the same text through any library,
1.8 to 12.7 % WER against the uploader's on eight talks (measured 2026-11-25). A video with neither is refused. The
audio's language is the caller's word, else the site's, else the one the site's recognition heard. The length is read
from the site and held to the limit before a caption is fetched. The summary is the LLM's answer under a schema, from
a versioned prompt bank; the Markdown says which track, which model and which prompt wrote what it holds. The
transcript is cut into paragraphs of `paragraph` seconds, each led by its instant, linked to that moment of the video.

Five steps: the video read, its captions fetched, the summary written, the Markdown rendered, the file kept."""

from itertools import groupby
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import msgspec

from e_organon.models.error import NoCaptionsError, VideoTooLongError
from e_organon.models.flow import Done, Event, Step
from e_organon.models.video import DIGEST_SCHEMA, DIGEST_VERSION, DigestAnswer, DigestIn, DigestOut, DigestPrompt
from e_organon.ports.video import Cue, Track, TrackKind, Video
from e_organon.services.flow import ToolFlow

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable
    from datetime import timedelta

    from e_organon.engines.artifact import ArtifactEngine
    from e_organon.ports.llm import LLMPort
    from e_organon.ports.video import VideoPort

STEPS: tuple[str, ...] = ("read", "captions", "summarize", "render", "keep")
### the uploader's words before the site's recognition of them.
RANK: Final = MappingProxyType({TrackKind.MANUAL: 0, TrackKind.AUTO: 1})


##### RENDER #####
class Render:
    """The digest as a document: what the video is, the summary, then the transcript paragraph by paragraph."""

    __slots__ = ("_answer", "_cues", "_model", "_paragraph", "_track", "_video")

    def __init__(
        self, video: Video, track: Track, cues: tuple[Cue, ...], answer: DigestAnswer, *, model: str, paragraph: float
    ) -> None:
        self._video, self._track, self._cues, self._answer = video, track, cues, answer
        self._model, self._paragraph = model, paragraph

    ##### PRIVATE #####

    @staticmethod
    def _common_clock(seconds: float) -> str:
        """The instant as `hh:mm:ss`, whole seconds."""
        hours, rest = divmod(int(max(0.0, seconds)), 3_600)
        minutes, secs = divmod(rest, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _markdown_paragraph(self, cues: Iterable[Cue]) -> str:
        """One paragraph led by its instant, linked to that moment of the video."""
        first, *rest = cues
        at = int(first.start)
        link = f"{self._video.url}{'&' if '?' in self._video.url else '?'}t={at}s"
        return f"**[{self._common_clock(at)}]({link})** " + " ".join(each.text for each in (first, *rest))

    def _markdown_transcript(self) -> list[str]:
        groups = groupby(self._cues, key=lambda each: int(each.start // self._paragraph))
        return [self._markdown_paragraph(cues) + "\n" for _, cues in groups]

    ############################################################

    ##### PUBLIC #####

    def markdown(self) -> bytes:
        """The whole digest: the video's shape, the summary, the key points, the transcript."""
        video, track = self._video, self._track
        lines = [
            f"# {video.title}",
            "",
            f"- url: {video.url}",
            f"- channel: {video.channel or 'unknown'}",
            f"- published: {video.published or 'unknown'}",
            f"- duration: {self._common_clock(video.duration)}",
            f"- language: {track.language}",
            f"- transcript: {track.kind} captions, {len(self._cues)} cues",
            f"- summary: {self._model}, prompt {DIGEST_VERSION}",
            "",
            "## Summary",
            "",
            self._answer.summary.strip(),
            "",
            "## Key points",
            "",
            *(f"- {each.strip()}" for each in self._answer.points),
            "",
            "## Transcript",
            "",
            *self._markdown_transcript(),
        ]
        return "\n".join(lines).encode()


##### TOOL #####
class DigestVideoService(ToolFlow[DigestIn, DigestOut]):
    """video/digest: a video's captions, whole, and the LLM's summary of them, kept as one Markdown."""

    __slots__ = ("_artifacts", "_limit", "_llm", "_paragraph", "_video")

    def __init__(
        self, video: VideoPort, llm: LLMPort, artifacts: ArtifactEngine, *, limit: timedelta, paragraph: timedelta
    ) -> None:
        self._video, self._llm, self._artifacts = video, llm, artifacts
        self._limit, self._paragraph = limit, paragraph.total_seconds()

    ##### PRIVATE #####

    def _events_bound(self, video: Video) -> None:
        """The video too long for the tool is refused on the site's word, no caption fetched."""
        match video.duration <= self._limit.total_seconds():
            case False:
                msg = f"{video.url} runs {video.duration:.0f} s; the limit is {self._limit}"
                raise VideoTooLongError(msg)

    @staticmethod
    def _captions_pick(video: Video, wanted: str) -> Track:
        """The track to read: in the audio's language, the uploader's before the site's recognition."""
        heard = next((each.language for each in video.tracks if each.kind is TrackKind.AUTO), "")
        language = (wanted or video.language or heard).split("-")[0]
        ranked = sorted(
            (each for each in video.tracks if language and each.language.split("-")[0] == language),
            key=lambda each: RANK[each.kind],
        )
        match ranked:
            case [first, *_]:
                return first
            case _:
                msg = f"{video.url} has no captions in {language or 'its language'}"
                raise NoCaptionsError(msg)

    async def _summarize(self, video: Video, track: Track, cues: tuple[Cue, ...]) -> DigestAnswer:
        """The LLM's summary of the whole transcript in the track's language, held to the schema: the language named,
        since a prompt in English draws an English answer from a Spanish transcript (measured 2026-11-25)."""
        prompt = DigestPrompt.USER.format(
            language=track.language.split("-")[0],
            title=video.title,
            channel=video.channel,
            transcript=" ".join(each.text for each in cues),
        )
        answer = await self._llm.structured(DigestPrompt.SYSTEM, prompt, DIGEST_SCHEMA)
        return msgspec.convert(answer, DigestAnswer)

    ############################################################

    async def _events_run(self, data: DigestIn) -> AsyncIterator[Event]:
        yield Step(name=STEPS[0], index=0, total=len(STEPS))
        video = await self._video.read(data.url)
        self._events_bound(video)
        track = self._captions_pick(video, data.language)
        yield Step(name=STEPS[1], index=1, total=len(STEPS))
        cues = await self._video.captions(track)
        match cues:
            case ():
                msg = f"the {track.kind} {track.language} captions of {video.url} are empty"
                raise NoCaptionsError(msg)
        yield Step(name=STEPS[2], index=2, total=len(STEPS))
        answer = await self._summarize(video, track, cues)
        yield Step(name=STEPS[3], index=3, total=len(STEPS))
        markdown = Render(video, track, cues, answer, model=self._llm.model, paragraph=self._paragraph).markdown()
        yield Step(name=STEPS[4], index=4, total=len(STEPS))
        path = await self._artifacts.keep(markdown, video.id, ".md")
        yield Done(
            result=DigestOut(
                path=str(path),
                id=video.id,
                title=video.title,
                url=video.url,
                language=track.language,
                duration=video.duration,
                source=track.kind,
                cues=len(cues),
                summary=answer.summary,
                points=answer.points,
                model=self._llm.model,
                prompt=DIGEST_VERSION,
            )
        )
