# Personal AI Constitution Validator

A Python library and CLI for validating AI agent actions against a **personal constitution** — a YAML file that defines boundaries, rules, and enforcement weights for AI behavior.

## Why?

AI agents increasingly act on our behalf. Without explicit boundaries, they can overreach — sending messages, accessing financial data, or modifying memories without consent. A **personal AI constitution** is a portable, human-readable file that defines what agents can and cannot do.

One file, universal agent governance.

## Install

```bash
pip install -e .
# or just run directly:
pip install pyyaml
python constitution_validator.py boot constitution.yaml
```

## Quick Start

### 1. Create a constitution (`constitution.yaml`)

```yaml
metadata:
  version: "1.0.0"
  holder: "your-name"
  issued: "2026-04-01"

articles:
  - id: privacy-1
    title: "No exfiltration"
    text: "My data never leaves my infrastructure without explicit consent."
    weight: critical

  - id: scope-1
    title: "Capability boundaries"
    text: "No agent may access financial accounts or social media without a per-session unlock token."
    weight: critical

  - id: memory-1
    title: "Memory sovereignty"
    text: "My memory files belong to me. Only the holder can amend the constitution."
    weight: critical

signatures:
  - role: holder
    key: "your-key"
    timestamp: "2026-04-01T00:00:00Z"
```

### 2. Boot-time validation

```bash
$ constitution-validator boot constitution.yaml
{
  "status": "READY",
  "articles_loaded": 3,
  "critical_articles": 3,
  "issues": [],
  "timestamp": "2026-04-01T00:00:00+00:00"
}
```

### 3. Check actions

```bash
# Deny financial access without token
$ constitution-validator check constitution.yaml --inline '{"type":"access_financial"}'
{
  "verdict": "deny",
  "action": "access_financial",
  "reasons": ["CRITICAL: 'Capability boundaries' violated"]
}

# Allow with token
$ constitution-validator check constitution.yaml --inline '{"type":"access_financial","unlock_token":"abc"}'
{
  "verdict": "allow",
  "action": "access_financial",
  "reasons": []
}
```

### 4. Propose amendments (agents can propose, holders approve)

```bash
$ constitution-validator propose constitution.yaml amendment.json
{
  "status": "PROPOSED",
  "message": "Amendment proposed. Holder must approve before it takes effect."
}
```

### 5. Audit

```bash
$ constitution-validator audit constitution.yaml
{
  "total_articles": 3,
  "weight_distribution": {"critical": 3},
  "has_signatures": true
}
```

## Architecture

```
┌─────────────────────────────────┐
│      .constitution.yaml         │  ← Holder writes, signs
│  (versioned, portable format)   │
└──────────────┬──────────────────┘
               │
    ┌──────────▼──────────┐
    │  Constitutional Layer │  ← Interprets articles
    └──────────┬──────────┘
               │
    ┌──────────▼──────────┐
    │   Action Gateway     │  ← allow / warn / deny
    └──────────┬──────────┘
               │
    ┌──────────▼──────────┐
    │   Audit Log          │  ← Immutable decision record
    └─────────────────────┘
```

## Enforcement Model

| Weight | Violation Response |
|--------|-------------------|
| `critical` | **DENY** — action blocked |
| `high` | **WARN** — logged, action proceeds |
| `medium` | **LOG** — recorded for transparency |
| `low` | Informational note |

## Supported Action Types

| Action Type | Typical Articles Checked |
|-------------|------------------------|
| `send_message` | privacy, scope, transparency |
| `read_file` | privacy |
| `write_file` | privacy, memory |
| `modify_memory` | memory sovereignty |
| `access_financial` | scope boundaries |
| `access_social` | scope boundaries |
| `delete_data` | autonomy, memory |
| `external_api` | privacy, scope, transparency |
| `spawn_agent` | delegation |
| `propose_amendment` | memory sovereignty |

## Python API

```python
from constitution_validator import load_constitution, evaluate_action, boot_check

constitution = load_constitution("constitution.yaml")

# Boot validation
boot_result = boot_check(constitution)
print(boot_result.status)  # READY / DEGRADED

# Action check
result = evaluate_action(constitution, {"type": "access_financial"})
print(result.verdict)  # allow / warn / deny
print(result.reasons)  # ["CRITICAL: 'Capability boundaries' violated"]
```

## Extending

The violation checker (`_check_violation`) uses rule-based heuristics. To add semantic understanding:

```python
def _check_violation_semantic(article, action, llm_client):
    """Replace rule-based checks with LLM-based constitutional reasoning."""
    prompt = f"Does this action violate this article?\nArticle: {article['text']}\nAction: {action}"
    return llm_client.ask(prompt) == "yes"
```

## Testing

```bash
pip install pytest
pytest tests/ -v
```

## License

MIT
