# TraceOps investigation report

Recorded terminal report. Quotations, hypotheses and causal support retain their stored distinctions; references do not prove causation.

## Identity and recorded timestamps

```json
{
  "investigation_id": "251bb57b-d637-473c-90d0-266f82969e91",
  "terminal_status": "DONE",
  "created_at": "2026-12-22T18:32:40.554433+00:00",
  "completed_at": "2026-12-22T18:32:45.124254+00:00",
  "export_version": "investigation-export-v2",
  "display_encoding": "traceops-literal-v2",
  "response_redaction_version": "patterns-v2"
}
```

Unrecorded fields are absent. Read projections apply the named redaction policy; canonical stored evidence is unchanged. Parse JSON first. Then decode doubled backslashes as one literal backslash and single \u{HEX} escapes as Unicode, once. Hashes identify historical, sanitized and projected excerpts separately.

## Summary, failure details and confidence

```json
{
  "summary": "12 incident logs (ERROR 6, INFO 6). 2 quotations.",
  "service_counts": [
    {
      "service": "checkout",
      "total": 6,
      "ERROR": 3,
      "INFO": 3
    },
    {
      "service": "payment",
      "total": 6,
      "ERROR": 3,
      "INFO": 3
    }
  ],
  "confidence_level": "low",
  "mode": "offline_test_adapter"
}
```

## Observed quotations and recorded support

```json
{
  "observations": [
    {
      "text": "handler failure in new checkout path",
      "quote": "handler failure in new checkout path",
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db",
      "support": "exact_quotation",
      "truncated": false,
      "service": "payment",
      "severity": "ERROR"
    },
    {
      "text": "checkout request completed successfully",
      "quote": "checkout request completed successfully",
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:7f1b0717-836b-59b2-88cc-befcde7eef7a",
      "support": "exact_quotation",
      "truncated": false,
      "service": "payment",
      "severity": "INFO"
    }
  ]
}
```

## Primary hypothesis and recorded causal support

```json
{
  "primary_hypothesis": {
    "statement": "A root cause has not been established.",
    "causal_support": "unverified_hypothesis",
    "evidence_ids": [
      "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db"
    ]
  }
}
```

## Alternative hypotheses

```json
{
  "alternative_hypotheses": [
    {
      "statement": "Alternatives remain open.",
      "causal_support": "unverified_hypothesis",
      "evidence_ids": [
        "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db"
      ]
    }
  ]
}
```

## Contradictions and unknowns

```json
{
  "contradictions": [
    {
      "note": "Multiple severity levels are present; a claim that all requests failed is not established.",
      "evidence_ids": [
        "agg:251bb57b-d637-473c-90d0-266f82969e91:6ab7571d2a459e9f",
        "f325a7b2-c0a1-498d-a5af-7f7d06e31184:5d6849ac-5ea9-5f2e-9534-868ae535cb8a",
        "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db",
        "f325a7b2-c0a1-498d-a5af-7f7d06e31184:7f1b0717-836b-59b2-88cc-befcde7eef7a",
        "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d850b6dd-2859-5880-88b9-0f2194eab4a1"
      ]
    }
  ],
  "unknowns": [
    "Causation has not been verified.",
    "Synthetic offline verification does not establish diagnostic accuracy.",
    "Incident log sample / eligible by severity — ERROR 2/6, INFO 2/6. Severity alone cannot establish request outcomes.",
    "Quotations are selective. Some records or services may have no quotation.",
    "Window [2026-01-17T23:50:00Z, 2026-01-18T00:21:00Z) UTC across services. Release filter any. Other incidents and out-of-window logs excluded. Deployments (first four in window) and retrieved documents are shared context for checkout.",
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
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:bb201a5a-1f7c-52fe-a497-83585e387423",
      "timestamp": "2026-01-17T23:58:00Z"
    },
    {
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d850b6dd-2859-5880-88b9-0f2194eab4a1",
      "timestamp": "2026-01-18T00:00:00Z"
    },
    {
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db",
      "timestamp": "2026-01-18T00:01:30Z"
    },
    {
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:5d6849ac-5ea9-5f2e-9534-868ae535cb8a",
      "timestamp": "2026-01-18T00:04:00Z"
    },
    {
      "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:7f1b0717-836b-59b2-88cc-befcde7eef7a",
      "timestamp": "2026-01-18T00:05:30Z"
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
  "timing_ms": 4568.85,
  "attempt_timing_ms": 916.58,
  "peak_rss_mib": 295.86,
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
        "input_tokens_upper_bound": 1874,
        "output_tokens_upper_bound": 725,
        "external_calls": 0,
        "cost_usd": "0"
      }
    }
  ],
  "cache": {
    "embedding_miss": 1,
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
  "evidence_id": "agg:251bb57b-d637-473c-90d0-266f82969e91:6ab7571d2a459e9f",
  "source_type": "aggregate",
  "excerpt_sha256": "3d59be12775714630a94da2ac2d3f693aa10e230a487bb9741751c47f5cead20",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "[{\"count\":3,\"service\":\"checkout\",\"severity\":\"ERROR\"},{\"count\":3,\"service\":\"checkout\",\"severity\":\"INFO\"},{\"count\":3,\"service\":\"payment\",\"severity\":\"ERROR\"},{\"count\":3,\"service\":\"payment\",\"severity\":\"INFO\"}]",
  "source": {
    "query_version": "aggregate-v3",
    "filters": {
      "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
      "incident_id": "be0c5a2b-c5b4-5153-9b06-f1eea1944b22",
      "service": null,
      "release": null,
      "severity": null,
      "start": "2026-01-17T23:50:00Z",
      "end": "2026-01-18T00:21:00Z",
      "limit": 100
    },
    "counts": [
      {
        "service": "checkout",
        "severity": "ERROR",
        "count": 3
      },
      {
        "service": "checkout",
        "severity": "INFO",
        "count": 3
      },
      {
        "service": "payment",
        "severity": "ERROR",
        "count": 3
      },
      {
        "service": "payment",
        "severity": "INFO",
        "count": 3
      }
    ]
  },
  "sanitized_excerpt_sha256": "3d59be12775714630a94da2ac2d3f693aa10e230a487bb9741751c47f5cead20",
  "projected_excerpt_sha256": "3d59be12775714630a94da2ac2d3f693aa10e230a487bb9741751c47f5cead20",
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
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:5d6849ac-5ea9-5f2e-9534-868ae535cb8a",
  "source_type": "log",
  "excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "handler failure in new checkout path",
  "source": {
    "id": "5d6849ac-5ea9-5f2e-9534-868ae535cb8a",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:5d6849ac-5ea9-5f2e-9534-868ae535cb8a",
    "incident_id": "be0c5a2b-c5b4-5153-9b06-f1eea1944b22",
    "trace_id": "ed5be4e4-dfa4-5562-8fc1-44b39395a3fb",
    "service": "checkout",
    "release": "r17",
    "severity": "ERROR",
    "message": "handler failure in new checkout path",
    "ts": "2026-01-18T00:04:00Z"
  },
  "sanitized_excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "projected_excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db",
  "source_type": "log",
  "excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "handler failure in new checkout path",
  "source": {
    "id": "641d10ac-088c-573e-bdf1-ef149184e9db",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:641d10ac-088c-573e-bdf1-ef149184e9db",
    "incident_id": "be0c5a2b-c5b4-5153-9b06-f1eea1944b22",
    "trace_id": "8368c4b7-ef11-5410-90c7-13d884e06cd5",
    "service": "payment",
    "release": "r17",
    "severity": "ERROR",
    "message": "handler failure in new checkout path",
    "ts": "2026-01-18T00:01:30Z"
  },
  "sanitized_excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "projected_excerpt_sha256": "672abb9f6c142c01ae061774882fb273285cf3a12f3f059308f588d3853ec9ab",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:7f1b0717-836b-59b2-88cc-befcde7eef7a",
  "source_type": "log",
  "excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "checkout request completed successfully",
  "source": {
    "id": "7f1b0717-836b-59b2-88cc-befcde7eef7a",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:7f1b0717-836b-59b2-88cc-befcde7eef7a",
    "incident_id": "be0c5a2b-c5b4-5153-9b06-f1eea1944b22",
    "trace_id": "d22a02ac-2f27-574a-892f-6d0b793aaa27",
    "service": "payment",
    "release": "r17",
    "severity": "INFO",
    "message": "checkout request completed successfully",
    "ts": "2026-01-18T00:05:30Z"
  },
  "sanitized_excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "projected_excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:bb201a5a-1f7c-52fe-a497-83585e387423",
  "source_type": "deployment",
  "excerpt_sha256": "b07666081fd5ad117d12ed72be68b1ed4ee152c7797846dfc0ad866889b7b69a",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "{\"commit_sha\":\"63867158073f5f10146d523ac5b8ac250361786e\",\"deployed_at\":\"2026-01-17T23:58:00Z\",\"evidence_id\":\"f325a7b2-c0a1-498d-a5af-7f7d06e31184:bb201a5a-1f7c-52fe-a497-83585e387423\",\"id\":\"bb201a5a-1f7c-52fe-a497-83585e387423\",\"release\":\"r17\",\"schema_version\":1,\"service\":\"checkout\"}",
  "source": {
    "id": "bb201a5a-1f7c-52fe-a497-83585e387423",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:bb201a5a-1f7c-52fe-a497-83585e387423",
    "service": "checkout",
    "release": "r17",
    "deployed_at": "2026-01-17T23:58:00Z"
  },
  "sanitized_excerpt_sha256": "b07666081fd5ad117d12ed72be68b1ed4ee152c7797846dfc0ad866889b7b69a",
  "projected_excerpt_sha256": "b07666081fd5ad117d12ed72be68b1ed4ee152c7797846dfc0ad866889b7b69a",
  "read_projection_changed": false
}
```

```json
{
  "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d850b6dd-2859-5880-88b9-0f2194eab4a1",
  "source_type": "log",
  "excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "dataset_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184",
  "corpus_id": "bb91aba3-6d65-4d03-af23-a067b3ac8230",
  "tool_version": "evidence-tools-v3",
  "excerpt": "checkout request completed successfully",
  "source": {
    "id": "d850b6dd-2859-5880-88b9-0f2194eab4a1",
    "evidence_id": "f325a7b2-c0a1-498d-a5af-7f7d06e31184:d850b6dd-2859-5880-88b9-0f2194eab4a1",
    "incident_id": "be0c5a2b-c5b4-5153-9b06-f1eea1944b22",
    "trace_id": "a351460b-0e02-5ae9-8eb1-7cd47ca5f70b",
    "service": "checkout",
    "release": "r17",
    "severity": "INFO",
    "message": "checkout request completed successfully",
    "ts": "2026-01-18T00:00:00Z"
  },
  "sanitized_excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "projected_excerpt_sha256": "d9287dcd905a4d4055266634875c8ca52ca8058ce8b44d0b48a05079b3c417a3",
  "read_projection_changed": false
}
```
