import asyncio
import io
import logging
import re
import uuid
from pathlib import Path
from typing import TypeVar

from fastapi import HTTPException, Request
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.config import settings
from app.models.merchant import HardwareMerchant
from app.models.onboarding import OnboardingDocument
from app.models.user import User

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_DETAILS_SIZE = 32 * 1024
MAX_IMAGE_PIXELS = 25_000_000
VENDOR_DOCUMENTS = ("gstCertificate", "storePhoto", "tradeLicense", "panCard")
DRIVER_DOCUMENTS = ("licenseDoc", "vehicleRc", "insuranceDoc")
DOCUMENT_TYPES = frozenset(VENDOR_DOCUMENTS + DRIVER_DOCUMENTS)
IMAGE_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
CONTENT_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf"
}
LEGACY_PROOF = re.compile(r"/uploads/(proof_[a-zA-Z0-9_-]{0,30}_[0-9a-f]{8}\.(?:jpe?g|png|webp|pdf))")
DOCUMENT_ID = re.compile(r"[0-9a-f]{32}")
Application = TypeVar("Application", bound=BaseModel)


def merchant_proofs(merchant: HardwareMerchant | None, user: User | None) -> dict:
    if merchant and merchant.proof_documents:
        return merchant.proof_documents
    return (user.proof_documents or {}) if user else {}


def application_openapi(fields: tuple[str, ...]) -> dict:
    return {"requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": {
            "type": "object",
            "required": ["application", fields[0]],
            "properties": {
                "application": {"type": "string", "description": "JSON-encoded application details"},
                **{field: {"type": "string", "format": "binary"} for field in fields},
            },
        }}},
    }}


def document_kinds(proofs: dict | None, *, allow_legacy: bool = True) -> list[str]:
    return [
        kind for kind, ref in (proofs or {}).items()
        if kind in DOCUMENT_TYPES and isinstance(ref, str)
        and (DOCUMENT_ID.fullmatch(ref) or (allow_legacy and LEGACY_PROOF.fullmatch(ref)))
    ]


def validate_file_content(content: bytes, extension: str) -> bool:
    try:
        if extension == ".pdf":
            if not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
                return False
            pdf = PdfReader(io.BytesIO(content), strict=True)
            if pdf.is_encrypted:
                return False
            # Read the page tree without rendering pages or extracting content streams.
            return bool(len(pdf.pages))

        expected_format = IMAGE_FORMATS[extension]
        with Image.open(io.BytesIO(content), formats=[expected_format]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "is_animated", False):
                return False
            image.load()
        return True
    except (OSError, SyntaxError, ValueError, KeyError, TypeError, OverflowError, RecursionError,
            Image.DecompressionBombError, PyPdfError):
        return False


async def _request_clamav_scan(content: bytes) -> bytes:
    reader, writer = await asyncio.open_connection(settings.ONBOARDING_CLAMAV_HOST, settings.ONBOARDING_CLAMAV_PORT)
    try:
        writer.write(b"zINSTREAM\0")
        for offset in range(0, len(content), 64 * 1024):
            chunk = content[offset:offset + 64 * 1024]
            writer.write(len(chunk).to_bytes(4, "big") + chunk)
            await writer.drain()
        writer.write(b"\0\0\0\0")
        await writer.drain()
        return await reader.readuntil(b"\0")
    finally:
        writer.close()


async def scan_document(content: bytes) -> None:
    if not settings.ONBOARDING_CLAMAV_HOST:
        if settings.ENVIRONMENT.lower() in ("development", "test"):
            return
        raise HTTPException(status_code=503, detail="Document scanning is unavailable. Please try again later.")

    try:
        result = await asyncio.wait_for(_request_clamav_scan(content), timeout=15)
        if result == b"stream: OK\0":
            return
        if result.endswith(b" FOUND\0"):
            raise HTTPException(status_code=422, detail="A document failed the security scan. Upload a clean copy.")
    except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    logger.warning("Onboarding document scanner did not complete a scan")
    raise HTTPException(status_code=503, detail="Document scanning is unavailable. Please try again later.")


async def read_application(
    request: Request, schema: type[Application], fields: tuple[str, ...], *, require_document: bool = True,
) -> tuple[Application, dict[str, tuple[str, bytes]]]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Submit application details and documents together.")

    max_body_size = len(fields) * MAX_FILE_SIZE + MAX_DETAILS_SIZE + 16 * 1024
    content_length = request.headers.get("content-length", "")
    if content_length.isascii() and content_length.isdecimal() and (
        len(content_length) > 10 or int(content_length) > max_body_size
    ):
        raise HTTPException(status_code=413, detail="Onboarding request exceeds the maximum size.")
    body_too_large = False

    async def bounded_stream():
        nonlocal body_too_large
        length = 0
        async for chunk in request.stream():
            length += len(chunk)
            if length > max_body_size:
                body_too_large = True
                raise MultiPartException("Onboarding request exceeds the maximum size")
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers, bounded_stream(), max_files=len(fields), max_fields=1, max_part_size=MAX_DETAILS_SIZE
        ).parse()
    except MultiPartException as exc:
        if body_too_large:
            raise HTTPException(status_code=413, detail=exc.message) from None
        raise HTTPException(status_code=422, detail="Invalid onboarding form or too many attachments.") from None

    try:
        details = form.get("application")
        if not isinstance(details, str):
            raise HTTPException(status_code=422, detail="Application details are required.")
        try:
            application = schema.model_validate_json(details)
        except ValidationError as exc:
            # Validation errors must never echo submitted passwords or contact details.
            field = next((
                item['loc'][0] for item in exc.errors(include_input=False)
                if item['loc'] and item['loc'][0] in schema.model_fields
            ), None)
            detail = f"Check the {field.replace('_', ' ')} field." if field else "Application details are invalid."
            raise HTTPException(status_code=422, detail=detail) from None

        if require_document and fields[0] not in form:
            raise HTTPException(status_code=422, detail="The required proof document is missing.")
        documents = {}
        for kind, file in form.multi_items():
            if kind == "application":
                continue
            if kind not in fields or kind in documents or not isinstance(file, UploadFile):
                raise HTTPException(status_code=422, detail="Invalid or duplicate proof document type.")
            extension = Path(file.filename or "").suffix.lower()
            if extension not in CONTENT_TYPES or (kind == "storePhoto" and extension == ".pdf"):
                raise HTTPException(status_code=422, detail=f"Unsupported file type for {kind}.")
            content = await file.read(MAX_FILE_SIZE + 1)
            if len(content) > MAX_FILE_SIZE:
                raise HTTPException(status_code=413, detail=f"{kind} exceeds the 10 MB limit.")
            await scan_document(content)
            if not await run_in_threadpool(validate_file_content, content, extension):
                raise HTTPException(status_code=422, detail=f"{kind} is not a readable, supported document.")
            documents[kind] = (extension, content)
        return application, documents
    finally:
        await form.close()


def attach_documents(db: AsyncSession, user_id: str, documents: dict[str, tuple[str, bytes]]) -> dict[str, str]:
    references = {}
    for kind, (extension, content) in documents.items():
        document_id = uuid.uuid4().hex
        db.add(OnboardingDocument(id=document_id, user_id=user_id, extension=extension, content=content))
        references[kind] = document_id
    return references


async def download_document(
    db: AsyncSession, kind: str, proofs: dict | None, owner_id: str | None, *, allow_legacy: bool
) -> Response:
    ref = (proofs or {}).get(kind)
    missing = HTTPException(status_code=404, detail="Proof document not found.")
    if kind not in DOCUMENT_TYPES or not isinstance(ref, str):
        raise missing

    if owner_id and DOCUMENT_ID.fullmatch(ref):
        document = await db.get(OnboardingDocument, ref)
        if not document or document.user_id != owner_id or document.extension not in CONTENT_TYPES:
            raise missing
        extension, content = document.extension, document.content
    else:
        legacy_path = LEGACY_PROOF.fullmatch(ref) if allow_legacy else None
        if not legacy_path:
            raise missing
        path = Path("uploads") / legacy_path[1]
        if path.is_symlink() or not path.is_file():
            raise missing

        def read_legacy_file() -> bytes:
            with path.open("rb") as file:
                return file.read(MAX_FILE_SIZE + 1)

        try:
            content = await run_in_threadpool(read_legacy_file)
        except FileNotFoundError:
            raise missing from None
        extension = path.suffix
        if len(content) > MAX_FILE_SIZE or not await run_in_threadpool(validate_file_content, content, extension):
            raise HTTPException(status_code=422, detail="This older proof is unreadable. Request a new copy.")
        await scan_document(content)

    return Response(
        content,
        media_type=CONTENT_TYPES[extension],
        headers={
            "Content-Disposition": f'attachment; filename="{kind}{extension}"',
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )
