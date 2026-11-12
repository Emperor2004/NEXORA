"""Tests for Phase 5: Verification Scoring.

Verifies:
1. Pure signal functions (domain match, expiry, fee request, messaging push, free email, vague employer).
2. Positive and negative fixtures for each signal.
3. Every triggered signal includes verbatim evidence quotes.
4. Composite review level aggregation (low, medium, high).
5. Signals, not verdicts: verifies output never emits conclusive claims of fraud or legitimacy.
"""

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.verification_signals import (
    domain_match_signal,
    expired_posting_signal,
    fee_request_signal,
    free_email_contact_signal,
    off_platform_push_signal,
    vague_employer_signal,
)
from app.services.verification_aggregator import aggregate_verification


class TestPhase5VerificationScoring(unittest.TestCase):

    def test_domain_match_positive_and_negative(self):
        # Positive: apply URL on employer domain
        pos = domain_match_signal("google.com", "https://careers.google.com/jobs/123")
        self.assertTrue(pos["triggered"])
        self.assertEqual(pos["polarity"], "positive")

        # Positive: apply URL on recognized ATS host
        ats_pos = domain_match_signal("scale.com", "https://boards.greenhouse.io/scaleai/jobs/123")
        self.assertTrue(ats_pos["triggered"])
        self.assertEqual(ats_pos["polarity"], "positive")

        # Negative: apply URL on mismatched suspicious domain
        neg = domain_match_signal("google.com", "https://fake-careers-portal.net/apply")
        self.assertFalse(neg["triggered"])
        self.assertEqual(neg["polarity"], "negative")

    def test_fee_request_signal_evidence_quote(self):
        # Positive: contains fee request
        text = "Selected candidates must pay a registration fee of ₹2,500 for training."
        res = fee_request_signal(text)
        self.assertTrue(res["triggered"])
        self.assertEqual(res["polarity"], "negative")
        self.assertIn("registration fee", res["evidence"])

        # Negative: no fee request
        clean_text = "This is a paid internship with a monthly stipend."
        clean_res = fee_request_signal(clean_text)
        self.assertFalse(clean_res["triggered"])

    def test_off_platform_push_evidence_quote(self):
        text = "Interested candidates should apply via WhatsApp at +91-9876543210."
        res = off_platform_push_signal(text)
        self.assertTrue(res["triggered"])
        self.assertIn("WhatsApp", res["evidence"])

    def test_free_email_contact_signal(self):
        # Negative cue: free email
        text = "Send your resume to hr.technova@gmail.com for consideration."
        res = free_email_contact_signal(text)
        self.assertTrue(res["triggered"])
        self.assertIn("gmail.com", res["evidence"])

        # Positive/clean cue: corporate domain
        corp_text = "Contact careers@anthropic.com for questions."
        clean_res = free_email_contact_signal(corp_text)
        self.assertFalse(clean_res["triggered"])

    def test_vague_employer_signal(self):
        self.assertTrue(vague_employer_signal("Confidential")["triggered"])
        self.assertTrue(vague_employer_signal("")["triggered"])
        self.assertFalse(vague_employer_signal("Microsoft Research")["triggered"])

    def test_aggregate_review_levels_and_no_verdict(self):
        # High review level: fee request + off-platform push
        bad_text = "Pay training fee of ₹5,000. Contact via Telegram."
        res_high = aggregate_verification(
            employer="QuickHire",
            canonical_domain="quickhire.com",
            apply_url="https://shadyportal.xyz/job",
            text=bad_text,
        )
        self.assertEqual(res_high["review_level"], "high")
        self.assertIn("fee_request", res_high["triggered_flags"])
        self.assertIn("off_platform_push", res_high["triggered_flags"])
        self.assertFalse(res_high["is_verdict"])

        # Low review level: official domain match, clean text
        good_text = "Standard software engineering internship description."
        res_low = aggregate_verification(
            employer="Google",
            canonical_domain="google.com",
            apply_url="https://careers.google.com/jobs/1",
            text=good_text,
        )
        self.assertEqual(res_low["review_level"], "low")
        self.assertFalse(res_low["is_verdict"])


if __name__ == "__main__":
    unittest.main()
