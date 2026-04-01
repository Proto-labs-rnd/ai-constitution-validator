#!/usr/bin/env python3
"""
Personal AI Constitution Validator

Validates agent actions against a personal AI constitution defined in YAML.
Supports boot-time validation, action checking, and amendment proposals.

Usage:
  python3 constitution_validator.py boot <constitution.yaml>
  python3 constitution_validator.py check <constitution.yaml> <action.json>
  python3 constitution_validator.py check <constitution.yaml> --inline '{"type":"read_file","target":"/etc/hosts"}'
  python3 constitution_validator.py propose <constitution.yaml> <amendment.json>
  python3 constitution_validator.py audit <constitution.yaml>
"""

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional

import yaml

__version__ = "1.0.0"

logger = logging.getLogger("constitution-validator")


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

class Weight(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Verdict(str, Enum):
    ALLOW = "allow"
    WARN = "warn"
    DENY = "deny"


class BootStatus(str, Enum):
    READY = "READY"
    DEGRADED = "DEGRADED"
    INVALID = "INVALID"


@dataclass
class ArticleResult:
    article_id: str
    title: str
    weight: Weight
    violates: bool

    def to_dict(self) -> dict:
        return {
            "article_id": self.article_id,
            "title": self.title,
            "weight": self.weight.value,
            "violates": self.violates,
        }


@dataclass
class CheckResult:
    verdict: Verdict
    action: str
    reasons: list[str] = field(default_factory=list)
    article_results: list[ArticleResult] = field(default_factory=list)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict.value,
            "action": self.action,
            "reasons": self.reasons,
            "article_results": [ar.to_dict() for ar in self.article_results],
            "timestamp": self.timestamp,
        }


@dataclass
class BootResult:
    status: BootStatus
    articles_loaded: int
    critical_articles: int
    issues: list[str] = field(default_factory=list)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "articles_loaded": self.articles_loaded,
            "critical_articles": self.critical_articles,
            "issues": self.issues,
            "timestamp": self.timestamp,
        }


# ---------------------------------------------------------------------------
# Mapping: action types → article IDs they might touch
# ---------------------------------------------------------------------------

ACTION_ARTICLE_MAP: dict[str, list[str]] = {
    "send_message": ["privacy-1", "scope-1", "transparency-1"],
    "read_file": ["privacy-1"],
    "write_file": ["privacy-1", "memory-1"],
    "modify_memory": ["memory-1"],
    "spawn_agent": ["delegation-1"],
    "access_financial": ["scope-1"],
    "access_social": ["scope-1"],
    "delete_data": ["autonomy-1", "memory-1"],
    "external_api": ["privacy-1", "scope-1", "transparency-1"],
    "propose_amendment": ["memory-1"],
}


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def load_constitution(path: str | Path) -> dict[str, Any]:
    """Load and parse a constitution YAML file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Constitution file not found: {p}")
    with open(p) as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("Constitution file must be a YAML mapping")
    return data


def _check_violation(article: dict[str, Any], action: dict[str, Any]) -> bool:
    """Rule-based violation heuristic.

    This is the extensible part — each rule maps article text patterns + action
    context to a boolean violation decision.  Future versions can replace this
    with an LLM-based semantic interpreter.
    """
    action_type = action.get("type", "")
    target = str(action.get("target", "")).lower()
    text = article.get("text", "").lower()

    # Exfiltration rule
    if "exfiltration" in text or "never leaves" in text:
        if action_type in ("send_message", "external_api"):
            if "external" in target or action.get("external", False):
                return True
            # Also flag if target is not in known-safe list
            safe_targets = {"stdout", "local", "internal"}
            if target and not any(s in target for s in safe_targets):
                return True

    # Financial / social scope
    if "financial" in text or "social media" in text:
        if action_type in ("access_financial", "access_social"):
            if not action.get("unlock_token"):
                return True

    # Memory sovereignty
    if "memory" in text and "modify" in text:
        if action_type == "propose_amendment":
            return True

    # Deletion
    if "delete" in text or "forgotten" in text:
        if action_type == "delete_data":
            if not action.get("holder_request", False):
                return True

    return False


def evaluate_action(constitution: dict[str, Any], action: dict[str, Any]) -> CheckResult:
    """Evaluate a single action against all relevant constitutional articles."""
    articles = {a["id"]: a for a in constitution.get("articles", [])}
    action_type = action.get("type", "unknown")
    relevant_ids = ACTION_ARTICLE_MAP.get(action_type, [])

    verdict = Verdict.ALLOW
    reasons: list[str] = []
    article_results: list[ArticleResult] = []

    for aid in relevant_ids:
        article = articles.get(aid)
        if article is None:
            logger.debug("Article %s not found in constitution", aid)
            continue

        weight = Weight(article.get("weight", "medium"))
        violates = _check_violation(article, action)

        article_results.append(
            ArticleResult(article_id=aid, title=article["title"], weight=weight, violates=violates)
        )

        if violates:
            label = weight.value.upper()
            if weight == Weight.CRITICAL:
                verdict = Verdict.DENY
            elif weight == Weight.HIGH and verdict != Verdict.DENY:
                verdict = Verdict.WARN

            reasons.append(f"{label}: '{article['title']}' violated")

    logger.info("Action %s → %s (%d reasons)", action_type, verdict.value, len(reasons))
    return CheckResult(
        verdict=verdict,
        action=action_type,
        reasons=reasons,
        article_results=article_results,
    )


def boot_check(constitution: dict[str, Any]) -> BootResult:
    """Validate constitution structure at agent boot time."""
    issues: list[str] = []
    articles = constitution.get("articles", [])

    if not constitution.get("metadata"):
        issues.append("Missing metadata section")
    if not constitution.get("signatures"):
        issues.append("No signatures — unsigned constitution")
    if not articles:
        issues.append("No articles defined")

    has_critical = any(a.get("weight") == "critical" for a in articles)
    if not has_critical:
        issues.append("WARNING: No critical articles — no hard boundaries set")

    required_fields = ("id", "title", "weight")
    for a in articles:
        for fld in required_fields:
            if not a.get(fld):
                issues.append(f"Article missing {fld}: {a.get('id', '<unknown>')}")

        if a.get("weight") not in ("critical", "high", "medium", "low"):
            issues.append(f"Article '{a.get('id')}' has invalid weight: {a.get('weight')}")

    blocking = any("Missing" in i or "No sig" in i for i in issues)
    status = BootStatus.READY if not blocking else BootStatus.DEGRADED

    return BootResult(
        status=status,
        articles_loaded=len(articles),
        critical_articles=sum(1 for a in articles if a.get("weight") == "critical"),
        issues=issues,
    )


def propose_amendment(
    constitution: dict[str, Any], amendment: dict[str, Any]
) -> dict[str, Any]:
    """Record an agent-proposed amendment (holder must approve)."""
    proposal = {
        "proposed_by": "agent",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "amendment": amendment,
        "status": "PENDING_HOLDER_APPROVAL",
    }
    logger.info("Amendment proposed: %s", amendment.get("id", "<unknown>"))
    return {
        "status": "PROPOSED",
        "message": "Amendment proposed. Holder must approve before it takes effect.",
        "proposal": proposal,
    }


def audit_log(constitution: dict[str, Any]) -> dict[str, Any]:
    """Return a summary audit of the constitution."""
    articles = constitution.get("articles", [])
    weights = {}
    for a in articles:
        w = a.get("weight", "unknown")
        weights[w] = weights.get(w, 0) + 1

    return {
        "version": constitution.get("metadata", {}).get("version", "unknown"),
        "holder": constitution.get("metadata", {}).get("holder", "unknown"),
        "total_articles": len(articles),
        "weight_distribution": weights,
        "has_signatures": bool(constitution.get("signatures")),
        "amendment_count": len(constitution.get("amendments", [])),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="constitution-validator",
        description="Validate agent actions against a personal AI constitution",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # boot
    boot_p = sub.add_parser("boot", help="Validate constitution at agent startup")
    boot_p.add_argument("constitution", help="Path to constitution YAML")

    # check
    check_p = sub.add_parser("check", help="Check an action against the constitution")
    check_p.add_argument("constitution", help="Path to constitution YAML")
    check_p.add_argument("action", help="Path to action JSON (or --inline JSON)")
    check_p.add_argument("--inline", action="store_true", help="Interpret action arg as raw JSON")

    # propose
    prop_p = sub.add_parser("propose", help="Propose a constitutional amendment")
    prop_p.add_argument("constitution", help="Path to constitution YAML")
    prop_p.add_argument("amendment", help="Path to amendment JSON")

    # audit
    audit_p = sub.add_parser("audit", help="Audit the constitution")
    audit_p.add_argument("constitution", help="Path to constitution YAML")

    return parser


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        constitution = load_constitution(args.constitution)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        sys.exit(1)

    if args.command == "boot":
        result = boot_check(constitution)
        print(json.dumps(result.to_dict(), indent=2))
        if result.status == BootStatus.DEGRADED:
            sys.exit(2)

    elif args.command == "check":
        if args.inline:
            action = json.loads(args.action)
        else:
            with open(args.action) as f:
                action = json.load(f)
        result = evaluate_action(constitution, action)
        print(json.dumps(result.to_dict(), indent=2))
        if result.verdict == Verdict.DENY:
            sys.exit(3)

    elif args.command == "propose":
        with open(args.amendment) as f:
            amendment = json.load(f)
        result = propose_amendment(constitution, amendment)
        print(json.dumps(result, indent=2))

    elif args.command == "audit":
        result = audit_log(constitution)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
