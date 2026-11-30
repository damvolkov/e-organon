"""e_organon.mcp.registry: the MCP door's whole surface — every tool route, resource by resource, one tuple `main` registers
like the API's routers and the MCP lifespan reads into the engine's registry. A new tool is a new handler in its
resource's module, never an edit here but its module's line.

`CORE` is what every deployment serves; `routes` adds what a deployment turns on — the speech sidecar (`audio_transcribe`),
the OCR engine (`doc_ocr`), the signing key (`doc_sign`), the LLM (`video_digest`), the #tekton bridge — and `ROUTES` is everything, the surface the
tests hold the door to."""

from typing import Final

from litestar.handlers import HTTPRouteHandler

from e_organon.mcp.tools import audio, doc, health, image, organon, tekton, video

CORE: Final[tuple[HTTPRouteHandler, ...]] = (*health.ROUTES, *doc.ROUTES, *image.ROUTES, *organon.ROUTES)


def routes(*, bridge: bool, llm: bool, ocr: bool, sign: bool, speech: bool) -> tuple[HTTPRouteHandler, ...]:
    """The tools of a deployment: the core, and each optional section that is on."""
    return (
        *CORE,
        *(audio.ROUTES if speech else ()),
        *(doc.OCR_ROUTES if ocr else ()),
        *(doc.SIGN_ROUTES if sign else ()),
        *(tekton.ROUTES if bridge else ()),
        *(video.ROUTES if llm else ()),
    )


ROUTES: Final[tuple[HTTPRouteHandler, ...]] = routes(bridge=True, llm=True, ocr=True, sign=True, speech=True)
