"""investigate() copies the agent's answer into the returned report.

Before this, the KB agent's report always carried an empty root cause:
the model's JSON answer was computed and then discarded, so the archived
report and the MCP response to the DevOps Agent said nothing.
"""

from __future__ import annotations

import pytest

# Importing the archive tests installs the fake strands modules and exposes the
# agent module under test, so no Bedrock or network call can happen.
from tests.test_agent_archive import _StubAgent, agent_module  # noqa: F401


FENCED_ANSWER = """I checked the knowledge base.

```json
{
  "business_impact": "Shoppers see slow adoption checkouts.",
  "root_cause": {
    "fault_id": "db-overload",
    "confidence": "Medium",
    "description": "Documented hypothesis: Aurora lock contention."
  },
  "recommended_checks": ["Check BlockingSessionCount", "Check payforadoption p99"],
  "kb_citations": ["checkout-latency-scenario.md"],
  "remediation": "The KB documents no remediation beyond identifying the fault.",
  "escalation": {"sent": true, "message_id": "abc"}
}
```"""


@pytest.fixture
def no_archive(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_module.InvestigationReport, "archive_to_s3", lambda self, **_: "k"
    )


def _run(monkeypatch, answer: str):
    monkeypatch.setattr(agent_module, "create_agent", lambda: _StubAgent(answer))
    return agent_module.investigate("Checkout latency p99 above 2s")


def test_fenced_json_answer_fills_the_report(monkeypatch, no_archive) -> None:
    report = _run(monkeypatch, FENCED_ANSWER)
    assert report.status == "completed"
    assert report.business_impact == "Shoppers see slow adoption checkouts."
    assert report.root_cause.fault_id == "db-overload"
    assert report.root_cause.confidence == "medium"
    desc = report.root_cause.description
    assert desc.startswith("Documented hypothesis: Aurora lock contention.")
    assert "- Check BlockingSessionCount" in desc
    assert "KB citations: checkout-latency-scenario.md" in desc
    assert report.remediation == [
        "The KB documents no remediation beyond identifying the fault."
    ]


def test_unfenced_json_answer_is_parsed(monkeypatch, no_archive) -> None:
    answer = '{"root_cause": {"fault_id": "search-crash", "confidence": "high", "description": "Tasks stopped."}}'
    report = _run(monkeypatch, answer)
    assert report.root_cause.fault_id == "search-crash"
    assert report.root_cause.confidence == "high"
    assert report.root_cause.description == "Tasks stopped."
    assert report.business_impact == "Checkout latency p99 above 2s"


def test_unknown_confidence_falls_back_to_low(monkeypatch, no_archive) -> None:
    answer = '{"root_cause": {"fault_id": "x", "confidence": "somewhat", "description": "d"}}'
    assert _run(monkeypatch, answer).root_cause.confidence == "low"


def test_prose_answer_becomes_the_description(monkeypatch, no_archive) -> None:
    report = _run(monkeypatch, "Documented cause: checkout-degraded. No JSON here.")
    assert report.status == "completed"
    assert report.root_cause.fault_id == "unknown"
    assert report.root_cause.description == "Documented cause: checkout-degraded. No JSON here."
    assert report.business_impact == "Checkout latency p99 above 2s"


def test_malformed_json_falls_back_to_text(monkeypatch, no_archive) -> None:
    answer = "```json\n{not valid json}\n```"
    report = _run(monkeypatch, answer)
    assert report.root_cause.description == answer
