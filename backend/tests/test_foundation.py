from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from app.fixtures import FAMILIES, generate, write_bundle
from app.ingestion.jsonl import MAX_LINE_BYTES, MAX_UPLOAD_BYTES, canonical_json, parse_logs, redact
from app.schemas.records import DeploymentRecord, IncidentRecord, LogRecord, RecordError, utc_text


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.bundle = generate()
        self.log = json.loads(self.bundle.runtime["logs.jsonl"].splitlines()[0])

    def parse(self, value):
        return parse_logs(canonical_json(value))

    def test_log_round_trip(self):
        self.assertEqual(LogRecord.from_dict(self.log).to_dict(), self.log)

    def test_incident_round_trip(self):
        value = json.loads(self.bundle.runtime["incidents.jsonl"].splitlines()[0])
        self.assertEqual(IncidentRecord.from_dict(value).id, value["id"])

    def test_deployment_round_trip(self):
        value = json.loads(self.bundle.runtime["deployments.jsonl"].splitlines()[0])
        self.assertEqual(asdict(DeploymentRecord.from_dict(value)), value)

    def test_unknown_fields_rejected(self):
        self.assertEqual(self.parse(self.log | {"cause": "secret"}).rejections[0].code, "invalid_fields")

    def test_missing_field_rejected(self):
        del self.log["service"]
        self.assertEqual(self.parse(self.log).rejections[0].code, "invalid_fields")

    def test_schema_version_rejected(self):
        for version in (2, True, "1"):
            with self.subTest(version=version):
                self.assertEqual(self.parse(self.log | {"schema_version": version}).rejections[0].code,
                                 "unsupported_schema_version")

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(RecordError):
            utc_text("2026-01-01T00:00:00")

    def test_nonutc_timestamp_rejected(self):
        with self.assertRaises(RecordError):
            utc_text("2026-01-01T05:30:00+05:30")

    def test_equivalent_utc_normalized(self):
        self.assertEqual(utc_text("2026-01-01T00:00:00+00:00"), "2026-01-01T00:00:00Z")

    def test_bad_uuid_rejected(self):
        self.assertEqual(self.parse(self.log | {"id": "x"}).rejections[0].code, "invalid_uuid")

    def test_bad_service_rejected(self):
        self.assertEqual(self.parse(self.log | {"service": "../payment"}).rejections[0].code, "invalid_identifier")

    def test_bad_severity_rejected(self):
        self.assertEqual(self.parse(self.log | {"severity": "DROP TABLE"}).rejections[0].code, "invalid_severity")

    def test_wrong_field_type_safe(self):
        self.assertEqual(self.parse(self.log | {"severity": []}).rejections[0].code, "invalid_field_type")

    def test_oversized_message(self):
        self.assertEqual(self.parse(self.log | {"message": "x" * 8193}).rejections[0].code, "invalid_message")

    def test_mixed_validity_preserves_valid(self):
        parsed = parse_logs(canonical_json(self.log) + b"\n{broken\nnull\n")
        self.assertEqual(len(parsed.records), 1)
        self.assertEqual([(r.line, r.code) for r in parsed.rejections],
                         [(2, "invalid_json"), (3, "record_must_be_object")])

    def test_empty_upload_rejected(self):
        with self.assertRaisesRegex(RecordError, "empty_upload"):
            parse_logs(b"")

    def test_blank_row_reported(self):
        self.assertEqual(parse_logs(b"\n").rejections[0].line, 1)

    def test_duplicate_row_reported(self):
        parsed = parse_logs((canonical_json(self.log) + b"\n") * 2)
        self.assertEqual(len(parsed.records), 1)
        self.assertEqual(parsed.duplicate_lines, (2,))

    def test_conflicting_duplicate_rejected(self):
        parsed = parse_logs(canonical_json(self.log) + b"\n" + canonical_json(self.log | {"message": "changed"}))
        self.assertEqual(parsed.rejections[0].code, "source_id_conflict")
        self.assertEqual(parsed.records[0].message, self.log["message"])

    def test_duplicate_json_key_rejected(self):
        self.assertEqual(parse_logs(b'{"id":1,"id":2}').rejections[0].code, "duplicate_json_key")

    def test_invalid_utf8_rejected(self):
        self.assertEqual(parse_logs(b"\xff").rejections[0].code, "invalid_json")

    def test_nan_rejected(self):
        self.assertEqual(parse_logs(b'{"id":NaN}').rejections[0].code, "invalid_json")

    def test_limits(self):
        with self.assertRaisesRegex(RecordError, "upload_too_large"):
            parse_logs(b"x" * (MAX_UPLOAD_BYTES + 1))
        self.assertEqual(parse_logs(b"x" * (MAX_LINE_BYTES + 1)).rejections[0].code, "line_too_large")

    def test_row_limit(self):
        with self.assertRaisesRegex(RecordError, "too_many_rows"):
            parse_logs(b"{}\n" * 10001)

    def test_redaction(self):
        text = "a@example.com 4111 1111 1111 1111 Bearer secret token=abc user_id=alice"
        self.assertEqual(redact(text), "[REDACTED] [REDACTED] [REDACTED] [REDACTED] [REDACTED]")

    def test_errors_do_not_echo_secret(self):
        parsed = parse_logs(b'{"sentinel":"sensitive-value"}')
        self.assertNotIn("sensitive-value", repr(parsed))

    def test_redacted_record_and_hash(self):
        parsed = self.parse(self.log | {"message": "token=sensitive-value"})
        self.assertNotIn("sensitive-value", repr(parsed))
        self.assertEqual(parsed.records[0].message, "[REDACTED]")
        self.assertEqual(parsed.canonical_hash, self.parse(self.log | {"message": "token=sensitive-value"}).canonical_hash)

    def test_generator_deterministic(self):
        self.assertEqual(generate(), generate())
        self.assertNotEqual(generate(18), generate(17))

    def test_all_five_families(self):
        labels = json.loads(self.bundle.evaluator)["labels"]
        self.assertEqual({row["cause"] for row in labels}, set(FAMILIES))

    def test_labels_reference_real_records(self):
        ids = {r.id for r in parse_logs(self.bundle.runtime["logs.jsonl"]).records}
        for label in json.loads(self.bundle.evaluator)["labels"]:
            self.assertTrue(set(label["supporting_log_ids"]) <= ids)

    def test_runtime_has_no_label_keys(self):
        for name, body in self.bundle.runtime.items():
            self.assertNotIn(b'"cause"', body, name)
            self.assertNotIn(b'"supporting_log_ids"', body, name)

    def test_splits_have_distinct_ids_and_templates(self):
        tuning, heldout = generate(split="tuning"), generate(split="heldout")
        rows = lambda bundle: parse_logs(bundle.runtime["logs.jsonl"]).records
        self.assertFalse({r.id for r in rows(tuning)} & {r.id for r in rows(heldout)})
        errors = lambda bundle: {r.message for r in rows(bundle) if r.severity == "ERROR"}
        self.assertFalse(errors(tuning) & errors(heldout))

    def test_manifest_hashes(self):
        manifest = json.loads(self.bundle.runtime["manifest.json"])
        for name, digest in manifest["sha256"].items():
            self.assertEqual(digest, hashlib.sha256(self.bundle.runtime[name]).hexdigest())

    def test_output_isolation_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            runtime, labels = Path(root) / "runtime", Path(root) / "labels"
            with self.assertRaises(ValueError):
                write_bundle(self.bundle, runtime, runtime / "labels")
            write_bundle(self.bundle, runtime, labels)
            self.assertFalse((runtime / "ground_truth.json").exists())
            self.assertTrue((labels / "ground_truth.json").exists())
            with self.assertRaises(FileExistsError):
                write_bundle(self.bundle, runtime, labels)

    def test_invalid_generator_options(self):
        for kwargs in ({"seed": -1}, {"seed": True}, {"split": "test"}, {"cases_per_family": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                generate(**kwargs)

    def test_invalid_incident_window(self):
        value = json.loads(self.bundle.runtime["incidents.jsonl"].splitlines()[0])
        with self.assertRaisesRegex(RecordError, "invalid_time_window"):
            IncidentRecord.from_dict(value | {"ended_at": value["started_at"]})

    def test_impacted_service_consistency(self):
        value = json.loads(self.bundle.runtime["incidents.jsonl"].splitlines()[0])
        with self.assertRaises(RecordError):
            IncidentRecord.from_dict(value | {"impacted_services": ["database"]})

    def test_surrogate_message_rejected(self):
        payload = json.dumps(self.log | {"message": "\ud800"}).encode()
        self.assertEqual(parse_logs(payload).rejections[0].code, "invalid_message")

    def test_r17_main_scenario(self):
        first = json.loads(self.bundle.evaluator)["labels"][0]
        self.assertEqual(first["cause"], "deployment_regression")
        deployment = json.loads(self.bundle.runtime["deployments.jsonl"].splitlines()[0])
        self.assertEqual(deployment["release"], "r17")

    def test_fifty_case_bundle_valid(self):
        bundle = generate(cases_per_family=10, split="heldout")
        manifest = json.loads(bundle.runtime["manifest.json"])
        self.assertEqual(manifest["counts"], {"incidents": 50, "deployments": 50, "logs": 600})
        self.assertEqual(len(parse_logs(bundle.runtime["logs.jsonl"]).records), 600)

    def test_extremely_long_numeric_json_is_safe_rejection(self):
        parsed = parse_logs(b'{"id":' + b'9'*5000 + b'}')
        self.assertEqual(parsed.rejections[0].code, "invalid_json")

    def test_numeric_uuid_trace_identity_is_preserved(self):
        from app.security import safe_output
        trace='00000000-0000-4000-8000-000000000000'
        parsed=self.parse(self.log|{'trace_id':trace})
        self.assertFalse(parsed.rejections)
        self.assertEqual(parsed.records[0].trace_id,trace)
        self.assertEqual(safe_output({'trace_id':trace})['trace_id'],trace)


if __name__ == "__main__":
    unittest.main()
