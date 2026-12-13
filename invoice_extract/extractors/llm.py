"""Structured extraction with a language model, and the guard rails around it.

A model asked for JSON will sometimes return prose, a number as a string, or a
total that does not equal the lines above it. So the model never writes the
answer directly: it fills the same :class:`Invoice` schema the rule extractor
fills, pydantic validates it, the arithmetic is checked, and one repair round is
allowed before the call is reported as failed.

    extractor = LLMExtractor(OpenAIProvider(api_key="..."))
    invoice = extractor.extract(document.text)

Without a provider the rest of the pipeline still works: ``invoice_extract.pipeline``
falls back to the rule extractor and says so in ``invoice.extractor``.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol

from pydantic import ValidationError

from ..schema import Invoice

SYSTEM_PROMPT = """أنت محلل فواتير. تستخرج بيانات الفاتورة العربية وتعيدها JSON فقط بدون أي شرح.

المخطط المطلوب (كل الحقول اختيارية، واتركها null لو غير موجودة في المستند):
{
  "invoice_number": string|null,
  "issue_date": "YYYY-MM-DD"|null,
  "vendor_name": string|null,
  "vendor_tax_id": string|null,
  "customer_name": string|null,
  "customer_tax_id": string|null,
  "currency": "EGP"|"USD"|"SAR"|"EUR",
  "subtotal": number|null,
  "tax_rate": number|null,
  "tax_amount": number|null,
  "total": number|null,
  "line_items": [
    {"description": string, "quantity": number, "unit_price": number, "line_total": number}
  ]
}

القواعد:
1. انقل الأرقام كما هي في المستند بدون تقريب وبدون إعادة حساب.
2. لو الإجمالي في المستند لا يساوي مجموع البنود، اكتب الإجمالي كما هو مكتوب ولا تصححه.
3. لا تخترع قيمة غير موجودة. الحقل غير الموجود = null.
4. أعد JSON صالحًا فقط: بدون ``` ولا نص قبله أو بعده."""

USER_TEMPLATE = "نص الفاتورة:\n\n{text}"


class LLMError(RuntimeError):
    """The provider failed, or the model could not produce a valid invoice."""


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str: ...


class OpenAIProvider:
    """Chat Completions over plain HTTPS, so the project needs no SDK."""

    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", temperature: float = 0.0, timeout: int = 60):
        if not api_key:
            raise LLMError("OPENAI_API_KEY is empty")
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.timeout = timeout

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        request = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(f"OpenAI returned HTTP {exc.code}: {exc.read()[:300]!r}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise LLMError(f"OpenAI unreachable: {exc}") from exc
        try:
            return body["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"unexpected OpenAI response: {body}") from exc


class OllamaProvider:
    """A local model, free and offline once the model is pulled."""

    name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5:7b", timeout: int = 120):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(f"Ollama returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise LLMError(f"Ollama unreachable at {self.base_url}: {exc}") from exc
        return body.get("message", {}).get("content", "")


def _strip_fences(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("```")[1] if "```" in text[3:] else text[3:]
        text = text.removeprefix("json").strip()
    return text.strip()


class LLMExtractor:
    """Ask the model for the schema, validate it, and retry once with the errors."""

    def __init__(self, provider: Provider, max_attempts: int = 2):
        self.provider = provider
        self.max_attempts = max_attempts
        self.last_raw = ""

    def extract(self, text: str) -> Invoice:
        user = USER_TEMPLATE.format(text=text[:12000])
        last_error = ""
        for attempt in range(self.max_attempts):
            prompt = user if attempt == 0 else f"{user}\n\nمحاولتك السابقة رفضت لهذه الأسباب:\n{last_error}\nأعد JSON صحيحًا فقط."
            raw = self.provider.complete(SYSTEM_PROMPT, prompt)
            self.last_raw = raw
            try:
                payload = json.loads(_strip_fences(raw))
            except json.JSONDecodeError as exc:
                last_error = f"JSON غير صالح: {exc}"
                continue
            try:
                invoice = Invoice(**payload)
            except ValidationError as exc:
                last_error = f"المخطط غير مطابق: {exc.errors()[:3]}"
                continue
            invoice.extractor = "llm"
            return invoice
        raise LLMError(f"model did not return a valid invoice after {self.max_attempts} attempts: {last_error}")
