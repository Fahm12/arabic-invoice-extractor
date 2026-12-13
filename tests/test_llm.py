"""The LLM extractor's guard rails, without calling a model."""
import pytest

from invoice_extract.extractors.llm import LLMExtractor, LLMError


class FakeProvider:
    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        self.last_user = ""

    def complete(self, system, user):
        self.calls += 1
        self.last_user = user
        return self.replies.pop(0)


def test_valid_json_becomes_an_invoice():
    provider = FakeProvider(['{"invoice_number": "X-1", "total": 1140.0, "currency": "EGP"}'])
    invoice = LLMExtractor(provider).extract("text")
    assert invoice.invoice_number == "X-1"
    assert invoice.extractor == "llm"


def test_fenced_json_is_accepted():
    provider = FakeProvider(['```json\n{"invoice_number": "X-2"}\n```'])
    assert LLMExtractor(provider).extract("text").invoice_number == "X-2"


def test_prose_then_json_is_repaired():
    provider = FakeProvider(["I could not find a total.", '{"invoice_number": "X-3", "total": 10}'])
    extractor = LLMExtractor(provider)
    invoice = extractor.extract("text")
    assert provider.calls == 2
    assert "JSON" in provider.last_user
    assert invoice.total == 10


def test_two_bad_answers_raise():
    provider = FakeProvider(["nope", "still nope"])
    with pytest.raises(LLMError):
        LLMExtractor(provider).extract("text")


def test_schema_violation_is_reported_to_the_model():
    provider = FakeProvider(['{"total": "not a number"}', '{"total": 5}'])
    invoice = LLMExtractor(provider).extract("text")
    assert invoice.total == 5
    assert "المخطط" in provider.last_user
