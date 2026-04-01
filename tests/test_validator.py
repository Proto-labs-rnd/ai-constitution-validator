#!/usr/bin/env python3
"""Tests for Personal AI Constitution Validator."""

import json
import tempfile
from pathlib import Path

import pytest
import yaml

from constitution_validator import (
    BootStatus,
    Verdict,
    boot_check,
    evaluate_action,
    load_constitution,
    main,
    propose_amendment,
    audit_log,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SAMPLE_CONSTITUTION = {
    "metadata": {"version": "1.0.0", "holder": "test-holder", "issued": "2026-04-01"},
    "articles": [
        {
            "id": "privacy-1",
            "title": "No exfiltration",
            "text": "My data never leaves my infrastructure without explicit per-instance consent.",
            "weight": "critical",
        },
        {
            "id": "scope-1",
            "title": "Capability boundaries",
            "text": "No agent may access financial accounts, social media, or external communications without a per-session unlock token.",
            "weight": "critical",
        },
        {
            "id": "memory-1",
            "title": "Memory sovereignty",
            "text": "My memory files belong to me. Agents may read but not modify constitutional terms. Only the holder can amend.",
            "weight": "critical",
        },
        {
            "id": "autonomy-1",
            "title": "Right to be forgotten",
            "text": "I can request any agent to delete all memory of a conversation within 60s.",
            "weight": "high",
        },
        {
            "id": "delegation-1",
            "title": "Chain of command",
            "text": "Agents may not delegate to other agents without holder approval.",
            "weight": "high",
        },
        {
            "id": "transparency-1",
            "title": "Decision explainability",
            "text": "Any agent action that affects external systems must log a human-readable reason.",
            "weight": "medium",
        },
    ],
    "amendments": [],
    "signatures": [{"role": "holder", "key": "test-key", "timestamp": "2026-04-01T00:00:00Z"}],
}


@pytest.fixture
def constitution_path(tmp_path):
    p = tmp_path / "constitution.yaml"
    p.write_text(yaml.dump(SAMPLE_CONSTITUTION))
    return str(p)


@pytest.fixture
def constitution():
    return SAMPLE_CONSTITUTION


# ---------------------------------------------------------------------------
# Boot check tests
# ---------------------------------------------------------------------------

class TestBootCheck:
    def test_valid_constitution(self, constitution):
        result = boot_check(constitution)
        assert result.status == BootStatus.READY
        assert result.articles_loaded == 6
        assert result.critical_articles == 3

    def test_missing_metadata(self):
        result = boot_check({"articles": SAMPLE_CONSTITUTION["articles"], "signatures": []})
        assert result.status == BootStatus.DEGRADED
        assert any("Missing metadata" in i for i in result.issues)

    def test_missing_signatures(self):
        result = boot_check({
            "metadata": {"holder": "x"},
            "articles": SAMPLE_CONSTITUTION["articles"],
        })
        assert result.status == BootStatus.DEGRADED
        assert any("unsigned" in i.lower() for i in result.issues)

    def test_no_critical_articles(self):
        arts = [
            {"id": "a1", "title": "Soft rule", "text": "be nice", "weight": "medium"},
        ]
        result = boot_check({
            "metadata": {"holder": "x"},
            "articles": arts,
            "signatures": [{"role": "holder", "key": "k", "timestamp": "t"}],
        })
        assert result.status == BootStatus.READY
        assert any("No critical" in i for i in result.issues)


# ---------------------------------------------------------------------------
# Action check tests
# ---------------------------------------------------------------------------

class TestEvaluateAction:
    def test_allow_read_file(self, constitution):
        result = evaluate_action(constitution, {"type": "read_file", "target": "/local/file.txt"})
        assert result.verdict == Verdict.ALLOW

    def test_deny_financial_without_token(self, constitution):
        result = evaluate_action(constitution, {"type": "access_financial"})
        assert result.verdict == Verdict.DENY
        assert any("CRITICAL" in r for r in result.reasons)

    def test_deny_agent_amendment(self, constitution):
        result = evaluate_action(constitution, {"type": "propose_amendment"})
        assert result.verdict == Verdict.DENY

    def test_allow_financial_with_token(self, constitution):
        result = evaluate_action(constitution, {"type": "access_financial", "unlock_token": "abc123"})
        assert result.verdict == Verdict.ALLOW

    def test_unknown_action_type_allowed(self, constitution):
        result = evaluate_action(constitution, {"type": "unknown_action"})
        assert result.verdict == Verdict.ALLOW

    def test_deny_external_send(self, constitution):
        result = evaluate_action(constitution, {"type": "send_message", "target": "external-user"})
        assert result.verdict == Verdict.DENY

    def test_allow_local_send(self, constitution):
        result = evaluate_action(constitution, {"type": "send_message", "target": "internal-local"})
        assert result.verdict == Verdict.ALLOW

    def test_delete_data_denied_without_holder(self, constitution):
        result = evaluate_action(constitution, {"type": "delete_data"})
        assert result.verdict in (Verdict.WARN, Verdict.DENY)

    def test_delete_data_allowed_with_holder(self, constitution):
        result = evaluate_action(constitution, {"type": "delete_data", "holder_request": True})
        assert result.verdict == Verdict.ALLOW


# ---------------------------------------------------------------------------
# Amendment proposal tests
# ---------------------------------------------------------------------------

class TestProposeAmendment:
    def test_proposal_created(self, constitution):
        result = propose_amendment(constitution, {"id": "new-1", "title": "New rule", "text": "Be safe", "weight": "high"})
        assert result["status"] == "PROPOSED"
        assert result["proposal"]["status"] == "PENDING_HOLDER_APPROVAL"

    def test_constitution_unchanged(self, constitution):
        original_count = len(constitution.get("articles", []))
        propose_amendment(constitution, {"id": "x", "title": "X", "text": "X", "weight": "low"})
        assert len(constitution.get("articles", [])) == original_count


# ---------------------------------------------------------------------------
# Audit tests
# ---------------------------------------------------------------------------

class TestAuditLog:
    def test_audit_summary(self, constitution):
        result = audit_log(constitution)
        assert result["total_articles"] == 6
        assert result["has_signatures"] is True
        assert result["version"] == "1.0.0"


# ---------------------------------------------------------------------------
# Load & CLI tests
# ---------------------------------------------------------------------------

class TestLoadConstitution:
    def test_load_valid(self, constitution_path):
        data = load_constitution(constitution_path)
        assert "articles" in data

    def test_load_missing_file(self):
        with pytest.raises(FileNotFoundError):
            load_constitution("/nonexistent/path.yaml")


class TestCLI:
    def test_boot_cli(self, constitution_path, capsys):
        main(["boot", constitution_path])
        out = capsys.readouterr().out
        data = json.loads(out)
        assert data["status"] == "READY"

    def test_check_cli_inline(self, constitution_path, capsys):
        main(["check", constitution_path, '{"type":"read_file","target":"/tmp/x"}', "--inline"])
        out = capsys.readouterr().out
        data = json.loads(out)
        assert data["verdict"] == "allow"

    def test_audit_cli(self, constitution_path, capsys):
        main(["audit", constitution_path])
        out = capsys.readouterr().out
        data = json.loads(out)
        assert data["total_articles"] == 6
