"""HTTP service: POST an invoice, get checked JSON or a workbook back.

    uvicorn invoice_extract.api:app --reload

Endpoints
    GET  /health          liveness plus which extractors are configured
    GET  /schema          the JSON schema the response follows
    POST /extract         multipart PDF -> JSON
    POST /extract/excel   multipart PDF -> .xlsx download
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import __version__
from .pipeline import run, to_excel
from .schema import ExtractionResult, Invoice

app = FastAPI(
    title="Arabic invoice extractor",
    version=__version__,
    description="Read an Arabic invoice PDF, validate the numbers, and return structured data.",
)

MAX_BYTES = 8 * 1024 * 1024


def _llm():
    """Build an LLM extractor if one is configured, otherwise None."""
    provider_name = (os.environ.get("EXTRACTOR") or "").strip().lower()
    if provider_name != "llm":
        return None
    from .extractors.llm import LLMExtractor, OllamaProvider, OpenAIProvider

    if os.environ.get("OPENAI_API_KEY"):
        return LLMExtractor(OpenAIProvider(os.environ["OPENAI_API_KEY"], os.environ.get("OPENAI_MODEL", "gpt-4o-mini")))
    return LLMExtractor(OllamaProvider(os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")))


async def _save_upload(upload: UploadFile) -> Path:
    if not (upload.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="only PDF files are accepted")
    payload = await upload.read()
    if len(payload) > MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    handle.write(payload)
    handle.close()
    return Path(handle.name)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "extractor": (os.environ.get("EXTRACTOR") or "rules").lower(),
        "llm_configured": bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("EXTRACTOR", "").lower() == "llm"),
    }


@app.get("/schema")
def schema() -> dict:
    return Invoice.model_json_schema()


@app.post("/extract", response_model=ExtractionResult)
async def extract(file: UploadFile = File(...)) -> ExtractionResult:
    path = await _save_upload(file)
    try:
        return run(path, extractor=(os.environ.get("EXTRACTOR") or "rules").lower(), llm=_llm())
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - the client gets a readable 500, not a stack trace
        raise HTTPException(status_code=500, detail=f"extraction failed: {exc}") from exc
    finally:
        path.unlink(missing_ok=True)


@app.post("/extract/excel")
async def extract_excel(file: UploadFile = File(...)) -> FileResponse:
    path = await _save_upload(file)
    try:
        result = run(path, extractor=(os.environ.get("EXTRACTOR") or "rules").lower(), llm=_llm())
        target = Path(tempfile.mkdtemp()) / f"{(result.invoice.invoice_number or 'invoice')}.xlsx"
        to_excel(result, target)
        return FileResponse(
            target,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=target.name,
        )
    finally:
        path.unlink(missing_ok=True)
