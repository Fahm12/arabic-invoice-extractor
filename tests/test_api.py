"""The HTTP surface, exercised without a running server."""
from pathlib import Path

from fastapi.testclient import TestClient

from invoice_extract.api import app

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"
client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_schema_is_served():
    response = client.get("/schema")
    assert response.status_code == 200
    assert "invoice_number" in response.json()["properties"]


def test_extract_returns_the_invoice_and_the_issues():
    with (SAMPLES / "invoice_004_bad_total.pdf").open("rb") as handle:
        response = client.post("/extract", files={"file": ("invoice.pdf", handle, "application/pdf")})
    assert response.status_code == 200
    body = response.json()
    assert body["invoice"]["invoice_number"] == "SF-2026-77"
    assert body["needs_review"] is True
    assert body["issues"][0]["code"] == "total_mismatch"


def test_excel_endpoint_returns_a_workbook():
    with (SAMPLES / "invoice_001.pdf").open("rb") as handle:
        response = client.post("/extract/excel", files={"file": ("invoice.pdf", handle, "application/pdf")})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert response.content[:2] == b"PK"


def test_non_pdf_is_rejected():
    response = client.post("/extract", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 415
