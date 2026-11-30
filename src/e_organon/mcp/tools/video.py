"""e_organon.mcp.tools.video: the video/ section as tools — the twin of `api/router/video`, whose very handlers they are.

The digest rides only where the LLM does: a deployment without `LLM_ENABLED` never sees `video_digest` in the catalog."""

from typing import Final

from e_organon.api.router import video as router
from e_organon.infra.auth.models import Access
from e_organon.infra.mcp.models import MCPTool
from e_organon.mcp.refusals import REFUSALS

##### TOOLS — what a client is told #####
DIGEST: Final = MCPTool(
    name="video_digest",
    title="Digest a video",
    description=(
        "One YouTube video by `url` into a Markdown of its whole transcript and a summary of it: the uploader's "
        "captions in the audio's language first, the site's automatic ones second — no audio downloaded, none heard; "
        "a video with neither is refused. `language` (two-letter) names the captions' language where the site does "
        "not, or says it wrong. The summary (`summary`, `points`) is written by the deployment's LLM in the "
        "transcript's language and comes back with the answer; `source` says who wrote the transcript; the Markdown "
        "lands in the outbox as `path`, the transcript in one-minute paragraphs linked to their moment. Up to 4 h. "
        "Long videos: ask with organon_submit and read with organon_job."
    ),
    read_only=False,
)


##### ROUTES #####
### served only where the LLM is on (LLM_ENABLED).
ROUTES: Final = (DIGEST.route(Access.USER, dependencies=router.TOOL_DEPS, exception_handlers=REFUSALS)(router.digest),)
