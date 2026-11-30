"""api.router.video: the video/ section — one route per canonical tool, streamed, batched or queued by the request.

A handler only hands the request and its arguments to the tool's workflow on the sealed graph
(`graph.services.video.<tool>`); `api.stream` decides the reading. The MCP twin (`mcp/tools/video`) is this handler."""

from typing import Any, Final

from litestar import Request, post
from litestar.di import NamedDependency, Provide
from litestar.handlers import HTTPRouteHandler
from litestar.params import JSONBody

from e_organon.api.deps import DepKey, graph
from e_organon.api.security import SECURITY
from e_organon.api.stream import answer
from e_organon.infra.auth.guard import OPT
from e_organon.infra.auth.models import Access
from e_organon.infra.state import State
from e_organon.models.video import DigestIn

TOOL_DEPS: Final[dict[str, Provide]] = {DepKey.GRAPH.value: Provide(graph, sync_to_thread=False)}


##### HANDLERS #####
async def digest(data: JSONBody[DigestIn], request: Request[Any, Any, Any], graph: NamedDependency[State]) -> Any:
    """video/digest: one video's address into a Markdown of its whole transcript and the LLM's summary of it."""
    return await answer(request, graph.services.video.digest, data)


##### ROUTES #####
def routes(*handlers: Any) -> tuple[HTTPRouteHandler, ...]:
    """One `POST /video/<name>` route for each handler."""
    return tuple(
        post(
            f"/video/{handler.__name__}",
            name=f"video.{handler.__name__}",
            status_code=200,
            tags=["video"],
            opt=OPT[Access.USER],
            security=SECURITY,
            dependencies=TOOL_DEPS,
        )(handler)
        for handler in handlers
    )


### served only where the LLM is on (LLM_ENABLED); the section has no unconditional tool yet.
ROUTES: tuple[HTTPRouteHandler, ...] = routes(digest)
