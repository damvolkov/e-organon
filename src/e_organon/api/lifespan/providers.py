"""api.lifespan.providers: open every provider on one exit stack.

The concern owns its subtree as a typed section: `ProvidersState` names each provider by the port the
consumers (api.deps, routers, engines) may ask of it, so the graph carries contracts, not classes. Each
provider is a singleton built here, enters the shared `AsyncExitStack` in field order, and they close
in reverse when the stack unwinds. Every provider is one line per block — its import, its field, its
construction — so an exported project that drops a driver loses exactly those lines. Their health is the
engines' concern (`api/lifespan/engines`)."""

from collections.abc import AsyncGenerator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING

from litestar import Litestar

from e_organon.api.state import AppState
from e_organon.infra.logger import logger
from e_organon.infra.settings import settings as st
from e_organon.ports.auth import AuthPort
from e_organon.ports.coder import CoderPort
from e_organon.ports.compose import ComposePort
from e_organon.ports.cutout import CutoutPort
from e_organon.ports.database import DatabaseListenPort, DatabasePort
from e_organon.ports.documents import DocumentPort
from e_organon.ports.http import HTTPPort
from e_organon.ports.llm import LLMPort
from e_organon.ports.markdown import MarkdownPort
from e_organon.ports.media import MediaPort
from e_organon.ports.ocr import OcrPort
from e_organon.ports.pages import PagesPort
from e_organon.ports.pdf import PdfPort
from e_organon.ports.provider import Provider
from e_organon.ports.render import RenderPort
from e_organon.ports.sign import SignPort
from e_organon.ports.stage import StagePort
from e_organon.ports.store import StorePort
from e_organon.ports.transcribe import TranscribePort
from e_organon.ports.video import VideoPort
from e_organon.providers.adapters.compose.typst import TypstAdapter
from e_organon.providers.adapters.cutout.opencv import OpencvAdapter
from e_organon.providers.adapters.markdown.anytomd import AnytomdAdapter
from e_organon.providers.adapters.media.ffmpeg import FfmpegAdapter
from e_organon.providers.adapters.ocr.rapidocr import RapidocrAdapter
from e_organon.providers.adapters.pages.liteparse import LiteparseAdapter
from e_organon.providers.adapters.pdf.pikepdf import PikepdfAdapter
from e_organon.providers.adapters.render.pdfium import PdfiumAdapter
from e_organon.providers.adapters.sign.pyhanko import PyhankoAdapter
from e_organon.providers.adapters.stage.teams import TeamsStageAdapter
from e_organon.providers.drivers.auth.postgres import PostgresAuthDriver
from e_organon.providers.drivers.coder.claude import ClaudeDriver
from e_organon.providers.drivers.database.asyncpg import AsyncpgDriver
from e_organon.providers.drivers.database.psqlpy import PsqlpyDriver
from e_organon.providers.drivers.documents.docling import DoclingDriver
from e_organon.providers.drivers.http.wreq import WreqDriver
from e_organon.providers.drivers.llm.openai import OpenaiDriver
from e_organon.providers.drivers.speech.moss import MossDriver
from e_organon.providers.drivers.store.sqlite import SqliteDriver
from e_organon.providers.drivers.video.ytdlp import YtdlpDriver

if TYPE_CHECKING:
    from pathlib import Path

### the roles a deployment may leave empty: each stays out of `named` (and the health survey) until its setting is set.
OPTIONAL: frozenset[str] = frozenset({"docling", "llm", "moss", "ocr", "sign"})


##### SECTION #####
@dataclass(frozen=True, slots=True)
class ProvidersState:
    """The typed providers section: fields named by role, typed by the port the role speaks.

    `store` is the KV edge the app's records live on; `auth` is where accounts and keys live, over `database`, the
    service's one SQL pool; `queue` is the pool of the queue's own database, asyncpg — PgQueuer's catalog queries return
    `name[]`, which psqlpy cannot decode: on it the schema never installs and the queue falls to memory; `coder` is the engineer harness the tekton
    tools drive; any further field is an optional provider the export may drop. The providers are singletons —
    factory machinery comes later."""

    store: StorePort
    http: HTTPPort
    database: DatabasePort
    ### the queue's database, apart from the service's (QUEUE_DSN): the durable background rides on it.
    queue: DatabaseListenPort
    auth: AuthPort
    markdown: MarkdownPort
    pages: PagesPort
    pdf: PdfPort
    render: RenderPort
    cutout: CutoutPort
    compose: ComposePort
    media: MediaPort
    ### who speaks in a meeting's video: pure pixels, nothing to fetch, always open; it names speakers only with an OCR.
    stage: StagePort
    ### a video site: the library is in process, the site is asked only by a call — always open.
    video: VideoPort
    ### the coder opens only with the bridge on (TEKTON_PROFILES): the public image carries no Claude CLI.
    coder: CoderPort | None
    ### docling-serve is optional: present only when DOCLING_URL is set — the doc tools read without it.
    docling: DocumentPort | None
    ### the speech sidecar opens only with its server configured (MOSS_URL): without it there is no `audio/transcribe`.
    moss: TranscribePort | None
    ### the OCR engine opens only with the tool on (OCR_ENABLED): its models are fetched at that start, never otherwise.
    ocr: OcrPort | None
    ### the signer opens only with its key configured (SIGN_P12): without it there is no `doc/sign` and no key is read.
    sign: SignPort | None
    ### the LLM opens only with LLM_ENABLED: without it there is no `video/digest`.
    llm: LLMPort | None

    @property
    def named(self) -> Mapping[str, Provider]:
        """Every provider by its role, in field order — what the health engine surveys."""
        return {each.name: found for each in fields(self) if (found := getattr(self, each.name)) is not None}


##### FACTORIES #####
def anytomd() -> AnytomdAdapter:
    """The any-format reader, MD_*."""
    return AnytomdAdapter(
        vision_base_url=st.MD_VISION_BASE_URL,
        vision_api_key=st.MD_VISION_API_KEY,
        vision_model=st.MD_VISION_MODEL,
        vision_prompt=st.MD_VISION_PROMPT,
        image_describe=st.MD_IMAGE_DESCRIBE,
        max_input_bytes=st.MD_MAX_INPUT_BYTES,
        pdf_workers=st.MD_PDF_WORKERS,
        pdf_ocr=st.MD_PDF_OCR,
        pdf_language=st.MD_PDF_LANGUAGE,
        strict=st.MD_STRICT,
        extract_comments=st.MD_EXTRACT_COMMENTS,
    )


def liteparse() -> LiteparseAdapter:
    """The fast page reader, DOC_WORKERS / DOC_OCR / DOC_OCR_LANGUAGE; its OCR models in doc/'s subtree of ORGANON_DATA
    unless DOC_TESSDATA names another place."""
    tessdata = st.DOC_TESSDATA or st.ORGANON_DATA / "doc" / "models" / "tessdata"
    return LiteparseAdapter(
        workers=st.DOC_WORKERS, ocr=st.DOC_OCR, tessdata=tessdata.expanduser(), ocr_language=st.DOC_OCR_LANGUAGE
    )


def rapidocr() -> RapidocrAdapter:
    """The OCR engine, its models in doc/'s subtree of ORGANON_DATA."""
    return RapidocrAdapter(models=st.ORGANON_DATA.expanduser() / "doc" / "models" / "rapidocr")


def pyhanko(p12: Path) -> PyhankoAdapter:
    """The PAdES signer on the PKCS#12 SIGN_P12, its password and its optional time-stamp authority."""
    return PyhankoAdapter(
        p12=p12.expanduser(),
        password=st.SIGN_P12_PASSWORD.get_secret_value(),
        tsa_url=None if st.SIGN_TSA_URL is None else str(st.SIGN_TSA_URL),
    )


def docling_driver(http: HTTPPort) -> DoclingDriver:
    """The deep reader over docling-serve, DOCLING_*."""
    return DoclingDriver(
        http,
        url=st.DOCLING_URL,
        timeout=st.DOCLING_TIMEOUT,
        deadline=st.DOCLING_DEADLINE,
        poll=st.DOCLING_POLL,
        page_timeout=st.DOCLING_PAGE_TIMEOUT,
        formats=st.DOCLING_FORMATS,
        images=st.DOCLING_IMAGES,
        images_scale=st.DOCLING_IMAGES_SCALE,
        tables=st.DOCLING_TABLES,
        ocr=st.DOCLING_OCR,
        force_ocr=st.DOCLING_FORCE_OCR,
        ocr_engine=st.DOCLING_OCR_ENGINE,
        ocr_lang=st.DOCLING_OCR_LANG,
        backend=st.DOCLING_BACKEND,
        formulas=st.DOCLING_FORMULAS,
        pictures=st.DOCLING_PICTURES,
        charts=st.DOCLING_CHARTS,
        code=st.DOCLING_CODE,
    )


def ffmpeg() -> FfmpegAdapter:
    """The media reader, FFMPEG_*: its binaries are on the PATH, the image ships them."""
    return FfmpegAdapter(timeout=st.FFMPEG_TIMEOUT, stall=st.FFMPEG_STALL)


def moss_driver(http: HTTPPort) -> MossDriver:
    """The speech transcriber over its sidecar, MOSS_*."""
    return MossDriver(
        http, url=st.MOSS_URL, model=st.MOSS_MODEL, deadline=st.MOSS_DEADLINE, max_new_tokens=st.MOSS_MAX_NEW_TOKENS
    )


def ytdlp() -> YtdlpDriver:
    """The video site reader, YTDLP_*."""
    return YtdlpDriver(extractors=st.YTDLP_EXTRACTORS, runtime=st.YTDLP_JS_RUNTIME, timeout=st.YTDLP_TIMEOUT)


def openai_driver(http: HTTPPort) -> OpenaiDriver:
    """The chat model over an OpenAI-compatible server, LLM_*."""
    return OpenaiDriver(
        http,
        url=st.LLM_URL,
        key=st.LLM_KEY,
        timeout=st.LLM_TIMEOUT,
        concurrency=st.LLM_CONCURRENCY,
        rpm=st.LLM_RPM,
        max_tokens=st.LLM_MAX_TOKENS,
        model=st.LLM_MODEL,
        extra=st.LLM_EXTRA,
    )


@asynccontextmanager
async def lifespan(app: Litestar) -> AsyncGenerator[None]:
    """Open every provider on the exit stack, then mount the typed section under `system.providers`."""
    system = AppState.of(app).system
    async with AsyncExitStack() as stack:
        enter = stack.enter_async_context
        store = await enter(SqliteDriver(path=st.DB_PATH, timeout=st.DB_TIMEOUT))
        http = await enter(
            WreqDriver(base_url=st.HTTP_BASE_URL, timeout=st.HTTP_TIMEOUT, agent=st.HTTP_AGENT, headers=st.HTTP_HEADERS)
        )
        database = await enter(PsqlpyDriver(dsn=st.POSTGRES_DSN, pool=st.POSTGRES_POOL, timeout=st.POSTGRES_TIMEOUT))
        queue = await enter(
            AsyncpgDriver(dsn=st.QUEUE_DSN, pool_min=st.ASYNCPG_POOL_MIN, pool=st.QUEUE_POOL, timeout=st.QUEUE_TIMEOUT)
        )
        auth = await enter(PostgresAuthDriver(database))
        markdown = await enter(anytomd())
        pages = await enter(liteparse())
        pdf = await enter(PikepdfAdapter(max_pages=st.ORGANON_MAX_PAGES, max_pixels=st.ORGANON_MAX_PIXELS))
        render = await enter(PdfiumAdapter(max_pages=st.ORGANON_MAX_PAGES))
        cutout = await enter(OpencvAdapter())
        compose = await enter(TypstAdapter(timeout=st.COMPOSE_TIMEOUT.total_seconds()))
        media = await enter(ffmpeg())
        stage = await enter(TeamsStageAdapter())
        video = await enter(ytdlp())
        coder = await enter(ClaudeDriver(st.TEKTON_CLAUDE)) if st.TEKTON_PROFILES else None
        docling = await enter(docling_driver(http)) if st.DOCLING_URL else None
        moss = await enter(moss_driver(http)) if st.MOSS_URL else None
        ocr = await enter(rapidocr()) if st.OCR_ENABLED else None
        sign = await enter(pyhanko(st.SIGN_P12)) if st.SIGN_P12 is not None else None
        llm = await enter(openai_driver(http)) if st.LLM_ENABLED else None
        providers = ProvidersState(
            store=store,
            http=http,
            database=database,
            queue=queue,
            auth=auth,
            markdown=markdown,
            pages=pages,
            pdf=pdf,
            render=render,
            cutout=cutout,
            compose=compose,
            media=media,
            stage=stage,
            video=video,
            coder=coder,
            docling=docling,
            moss=moss,
            ocr=ocr,
            sign=sign,
            llm=llm,
        )
        system.providers = providers
        logger.info("providers ready", providers=sorted(providers.named), step="START")
        yield
    logger.info("providers closed", step="STOP")
