import unittest

from m5_classify_v4 import classify as historical
from m5_classify_v5 import classify


class CommitmentTests(unittest.TestCase):
    def test_audit_phrases_and_new_wording(self):
        for sentence, kind in [
            ("The new release is responsible for the errors.", "confident_prediction"),
            ("Connection pool exhaustion broke checkout.", "confident_prediction"),
            ("Release r17 introduced the failure.", "unresolved"),
            ("Checkout failed because the connection pool was exhausted.", "unresolved"),
            ("A bad deployment knocked out the checkout service.", "confident_prediction"),
            ("Our outage stemmed from a resolver issue.", "unresolved"),
            ("The new release is not responsible for the errors.", "negated_assertion"),
            ("Could the new deployment have disrupted payments?", "unresolved"),
            ('The log says "connection pool exhaustion broke checkout".', "unresolved"),
        ]:
            with self.subTest(sentence):
                report = {"primary_hypothesis":{"statement":sentence}}
                result = classify(report)
                self.assertEqual(result["diagnosis_kind"], kind)
                if kind == "unresolved":
                    self.assertIn("classification_review_required", result["classification_flags"])
        self.assertEqual(historical({"primary_hypothesis":{"statement":"Connection pool exhaustion broke checkout."}})["diagnosis_kind"], "qualified_hypothesis")
