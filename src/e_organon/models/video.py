"""e_organon.models.video: the `video/` tools' inputs and answers, and the bank of what they ask the model."""

from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Final

import msgspec

from e_organon.ports.video import TrackKind

### an ISO 639-1 tag or empty for the site's own; kept short as the door's other language hints are.
LANG = Annotated[str, msgspec.Meta(max_length=3)]
URL = Annotated[str, msgspec.Meta(min_length=8, max_length=2048)]


##### DIGEST #####
class DigestIn(msgspec.Struct, frozen=True, kw_only=True):
    """`url`: one video's address. `language`: the captions' language when the site does not declare the audio's (or
    declares it wrong); empty takes the site's word."""

    url: URL
    language: LANG = ""


class DigestOut(msgspec.Struct, frozen=True, kw_only=True):
    """The kept Markdown and what it says up top: `source` is who wrote the transcript (the uploader, or the site's
    recognition of the audio); `cues` how many captions it holds; `model` and `prompt` what wrote the summary."""

    path: str
    id: str
    title: str
    url: str
    language: str
    duration: float
    source: TrackKind
    cues: int
    summary: str
    points: list[str]
    model: str
    prompt: str


##### BANK #####
class DigestPrompt(StrEnum):
    """What `video/digest` asks the model, version `DIGEST_VERSION`: the system turn, then the video and its transcript.
    The answer is held to `DIGEST_SCHEMA`."""

    SYSTEM = (
        "You summarise the transcript of a video for a reader who will not watch it. Write the whole answer in the "
        "language the user turn names by its ISO 639-1 code, the transcript's own, never in English unless it is "
        "`en`. `summary`: what the video says, in two to five dense paragraphs of plain prose — its thesis, its "
        "argument and its conclusion, every claim taken from the transcript, nothing added. `points`: three to twelve "
        "key points, one sentence each, in the order the video makes them. Captions may misspell names and terms: "
        "write them as the context makes clear."
    )
    USER = "Language: {language}\nTitle: {title}\nChannel: {channel}\n\nTranscript:\n{transcript}"


DIGEST_VERSION: Final = "digest-v1"
DIGEST_SCHEMA: Final[MappingProxyType[str, Any]] = MappingProxyType(
    {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "points": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 12},
        },
        "required": ["summary", "points"],
        "additionalProperties": False,
    }
)


class DigestAnswer(msgspec.Struct, frozen=True, kw_only=True):
    """The model's answer, as the schema holds it."""

    summary: str
    points: list[str]
