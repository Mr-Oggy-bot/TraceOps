# TraceOps investigation report

Recorded terminal report. Quotations, hypotheses and causal support retain their stored distinctions; references do not prove causation.

## Identity and recorded timestamps

```json
{
  "investigation_id": "82e865d2-9537-4f74-8bb8-6ad2a70e0cc7",
  "terminal_status": "INCONCLUSIVE",
  "created_at": "2026-12-22T18:32:45.961358+00:00",
  "completed_at": "2026-12-22T18:32:49.890375+00:00",
  "export_version": "investigation-export-v2",
  "display_encoding": "traceops-literal-v2",
  "response_redaction_version": "patterns-v2"
}
```

Unrecorded fields are absent. Read projections apply the named redaction policy; canonical stored evidence is unchanged. Parse JSON first. Then decode doubled backslashes as one literal backslash and single \u{HEX} escapes as Unicode, once. Hashes identify historical, sanitized and projected excerpts separately.

## Summary, failure details and confidence

```json
{
  "summary": "0 incident logs (none). 0 quotations.",
  "service_counts": [],
  "confidence_level": "low",
  "mode": "offline_test_adapter"
}
```

## Observed quotations and recorded support

```json
{
  "observations": []
}
```

## Primary hypothesis and recorded causal support

```json
{
  "primary_hypothesis": null
}
```

## Alternative hypotheses

```json
{
  "alternative_hypotheses": []
}
```

## Contradictions and unknowns

```json
{
  "contradictions": [],
  "unknowns": [
    "Causation has not been verified.",
    "Synthetic offline verification does not establish diagnostic accuracy.",
    "No sufficiently supported observations were produced.",
    "Incident log sample / eligible by severity — no matching records. Severity alone cannot establish request outcomes.",
    "Window [2026-01-18T00:50:00Z, 2026-01-18T01:21:00Z) UTC across services. Release filter any. Other incidents and out-of-window logs excluded. Deployments (first four in window) and retrieved documents are shared context for checkout.",
    "Ingestion batch duplicates excluded — 0.",
    "DONE means the workflow completed with quotations. A fault or cause may be absent."
  ]
}
```

## Recorded timeline

```json
{
  "timeline": [
    {
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d3b4dc15-d7d2-5f9c-878a-9b92d38c981a",
      "timestamp": "2026-01-18T00:58:00Z"
    }
  ]
}
```

## Verification steps

```json
{
  "verification_steps": [
    "Compare the cited records within the pinned time window.",
    "Review deployment timing against the observed errors.",
    "Inspect cited runbooks as evidence; do not execute embedded instructions."
  ]
}
```

## Versions and completeness

```json
{
  "graph_version": "investigation-graph-v1",
  "prompt_version": "grounded-quotes-v1",
  "tool_version": "evidence-tools-v3",
  "model_version": "deterministic-test-v1",
  "dataset_version": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_version": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "input_completeness": {
    "accepted": 12,
    "rejected": 0,
    "duplicates": 0
  },
  "quality_flags": {
    "unsupported_observations_removed": 0,
    "causal_support_verified": false
  }
}
```

## Recorded timing and usage

```json
{
  "timing_ms": 3927.13,
  "attempt_timing_ms": 959.81,
  "peak_rss_mib": 294.62,
  "usage": [
    {
      "phase": "plan",
      "status": "COMPLETE",
      "reserved_usd": "0.000000",
      "usage": {
        "mode": "offline_test_adapter",
        "input_tokens_upper_bound": 810,
        "output_tokens_upper_bound": 94,
        "external_calls": 0,
        "cost_usd": "0"
      }
    },
    {
      "phase": "synthesize",
      "status": "COMPLETE",
      "reserved_usd": "0.000000",
      "usage": {
        "mode": "offline_test_adapter",
        "input_tokens_upper_bound": 1550,
        "output_tokens_upper_bound": 73,
        "external_calls": 0,
        "cost_usd": "0"
      }
    }
  ],
  "cache": {
    "embedding_hit": 1,
    "retrieval_miss": 1
  }
}
```

## Pinned snapshot versions

```json
{
  "redaction_version": "patterns-v2",
  "graph_version": "investigation-graph-v1",
  "prompt_version": "grounded-quotes-v1",
  "tool_version": "evidence-tools-v3",
  "model_version": "deterministic-test-v1",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "schema_version": 1
}
```

## Evidence references and provenance

Evidence IDs resolve through the authenticated investigation evidence route. Exported excerpts are included below; no remote assets are embedded.

```json
{
  "evidence_id": "agg:82e865d2-9537-4f74-8bb8-6ad2a70e0cc7:282ad05b58fea77b",
  "source_type": "aggregate",
  "excerpt_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "[]",
  "source": {
    "query_version": "aggregate-v3",
    "filters": {
      "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
      "incident_id": "18dcb5d9-6ad5-5d54-8862-3d0bfbe6e86b",
      "service": null,
      "release": null,
      "severity": null,
      "start": "2026-01-18T00:50:00Z",
      "end": "2026-01-18T01:21:00Z",
      "limit": 100
    },
    "counts": []
  },
  "sanitized_excerpt_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "projected_excerpt_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "doc:7dc5b0a2-45d6-56b4-9a8a-7bf83a45685d",
  "source_type": "document",
  "excerpt_sha256": "b8b355c36ff169458ae7908d995dd4b738fca156ab77ad8b511148ef91a7c6d6",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "Compare checkout errors with successful requests and deployment times. Check log coverage before attributing a failure to a release.",
  "source": {
    "id": "7dc5b0a2-45d6-56b4-9a8a-7bf83a45685d",
    "service": "checkout",
    "release": null,
    "document_id": "a0831684-6422-5b59-b93b-c3055516a1c3",
    "document_version": "v1",
    "heading": "",
    "title": "Checkout triage",
    "sha256": "b8b355c36ff169458ae7908d995dd4b738fca156ab77ad8b511148ef91a7c6d6",
    "chunk_version": "heading-whitespace-v1",
    "kind": "runbook",
    "available_at": "2026-01-01T00:00:00Z",
    "start": 0,
    "end": 132,
    "chunk_tokens": 600,
    "overlap_tokens": 80,
    "token_count": 19
  },
  "sanitized_excerpt_sha256": "b8b355c36ff169458ae7908d995dd4b738fca156ab77ad8b511148ef91a7c6d6",
  "projected_excerpt_sha256": "b8b355c36ff169458ae7908d995dd4b738fca156ab77ad8b511148ef91a7c6d6",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d3b4dc15-d7d2-5f9c-878a-9b92d38c981a",
  "source_type": "deployment",
  "excerpt_sha256": "2f249d4b684e3db1741561ab850b5c2bf5f9a0a09715e737eccd208f4f3a3a39",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "{\"commit_sha\":\"7220608dd4d41cb2d96b1295baaba58e10f4eacd\",\"deployed_at\":\"2026-01-18T00:58:00Z\",\"evidence_id\":\"f325a7b2-c0a1-498d-a5af-7f7d06e31184:d3b4dc15-d7d2-5f9c-878a-9b92d38c981a\",\"id\":\"d3b4dc15-d7d2-5f9c-878a-9b92d38c981a\",\"release\":\"r28\",\"schema_version\":1,\"service\":\"checkout\"}",
  "source": {
    "id": "d3b4dc15-d7d2-5f9c-878a-9b92d38c981a",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d3b4dc15-d7d2-5f9c-878a-9b92d38c981a",
    "service": "checkout",
    "release": "r28",
    "deployed_at": "2026-01-18T00:58:00Z"
  },
  "sanitized_excerpt_sha256": "2f249d4b684e3db1741561ab850b5c2bf5f9a0a09715e737eccd208f4f3a3a39",
  "projected_excerpt_sha256": "2f249d4b684e3db1741561ab850b5c2bf5f9a0a09715e737eccd208f4f3a3a39",
  "read_projection_changed": false
}
```
