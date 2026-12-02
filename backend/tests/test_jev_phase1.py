"""Phase 1 unit tests: PII redactor, review-routing rules, and deeper JevProvider."""
import unittest
from unittest.mock import patch

from app.ai.jev_provider import JevProvider, QUESTIONS_BATCH_1, QUESTIONS_BATCH_2
from app.ai.redactor import redact_pii
from app.ai.review_rules import evaluate_review_routing
from app.risk_engine import calculate_risk


class TestRedactor(unittest.TestCase):
    def test_redacts_all_pii_types(self):
        text = (
            "My name is Priya Sharma. Call 9876543210 or +91 98765-43210, "
            "email priya@example.com, see https://example.com/help, "
            "ID 1234 5678 9012, PIN 560001."
        )
        redacted, count = redact_pii(text)
        self.assertGreaterEqual(count, 6)
        self.assertNotIn("Priya Sharma", redacted)
        self.assertNotIn("9876543210", redacted)
        self.assertNotIn("priya@example.com", redacted)
        self.assertNotIn("https://example.com/help", redacted)
        self.assertNotIn("1234 5678 9012", redacted)
        self.assertNotIn("560001", redacted)
        self.assertIn("[NAME]", redacted)
        self.assertIn("[EMAIL]", redacted)
        self.assertIn("[URL]", redacted)
        self.assertIn("[ID_NUMBER]", redacted)
        self.assertIn("[PHONE]", redacted)
        self.assertIn("[PIN_CODE]", redacted)


class TestReviewRules(unittest.TestCase):
    def _base_answers(self, **overrides):
        ans = {
            "immediate_danger": {"type": "noul", "answer": 0.2, "confidence": None},
            "weapon_access": {"type": "noul", "answer": 0.1, "confidence": None},
            "strangulation_or_choking": {"type": "noul", "answer": 0.1, "confidence": None},
            "needs_review": {"type": "noul", "answer": 0.2, "confidence": None},
            "urgency": {"type": "choice", "answer": "moderate", "confidence": 0.85},
        }
        ans.update(overrides)
        return ans

    def test_live_clean_no_review(self):
        needs, reasons, attn = evaluate_review_routing(
            narrative="He shouted at me during an argument last week and left the room.",
            jev_source="live",
            jev_answers=self._base_answers(),
            local_immediate_danger=False,
            local_weapon=False,
            risk_band="LOW",
        )
        self.assertFalse(needs)
        self.assertEqual(reasons, [])
        self.assertFalse(attn)

    def test_low_confidence_and_disagreement_and_short_narrative(self):
        ans = self._base_answers(
            immediate_danger={"type": "noul", "answer": 0.8, "confidence": None},
            urgency={"type": "choice", "answer": "high", "confidence": 0.45},
            needs_review={"type": "noul", "answer": 0.7, "confidence": None},
        )
        needs, reasons, attn = evaluate_review_routing(
            narrative="Short text.",
            jev_source="live",
            jev_answers=ans,
            local_immediate_danger=False,
            local_weapon=False,
            risk_band="MEDIUM",
        )
        self.assertTrue(needs)
        self.assertTrue(attn)  # immediate_danger 0.8 >= 0.7 while band < HIGH
        joined = " ".join(reasons)
        self.assertIn("short", joined.lower())
        self.assertIn("Low confidence", joined)
        self.assertIn("disagree on immediate_danger", joined)
        self.assertIn("needs_review", joined)

    def test_attention_flag_strangulation_and_not_set_when_high(self):
        ans = self._base_answers(
            strangulation_or_choking={"type": "noul", "answer": 0.65, "confidence": None},
        )
        _, _, attn_med = evaluate_review_routing(
            narrative="He grabbed my throat yesterday evening during an argument at home.",
            jev_source="live",
            jev_answers=ans,
            local_immediate_danger=False,
            local_weapon=False,
            risk_band="MEDIUM",
        )
        self.assertTrue(attn_med)

        _, _, attn_high = evaluate_review_routing(
            narrative="He grabbed my throat yesterday evening during an argument at home.",
            jev_source="live",
            jev_answers=ans,
            local_immediate_danger=False,
            local_weapon=False,
            risk_band="HIGH",
        )
        self.assertFalse(attn_high)


class TestJevProviderPhase1(unittest.TestCase):
    def test_offline_estimates_12_questions(self):
        with patch("app.ai.jev_provider.jev_credentials", return_value=("", "https://api.typesafe.ai/v1/systemone")):
            p = JevProvider()
            ai = p.analyze(
                "He hit me yesterday and threatened to kill me. He keeps checking my phone and follows me."
            )
        score, level, _ = calculate_risk(ai)
        self.assertEqual(score, 85)
        self.assertEqual(level, "HIGH")
        self.assertEqual(p.last_meta["jev_source"], "offline")
        self.assertEqual(p.last_meta["jev_model"], "local-rules")
        self.assertEqual(len(p.last_meta["jev_answers"]), 14)

    def test_live_mocked_redacts_pii_and_preserves_risk_score(self):
        captured_states = []

        def fake_post(state, questions, timeout=15):
            captured_states.append(state)
            answers = {}
            for qid, qdef in questions.items():
                if qdef["type"] == "noul":
                    answers[qid] = {"noul": 0.85 if qid in ("immediate_danger", "needs_review") else 0.15}
                elif qdef["type"] == "score":
                    answers[qid] = {"score": "moderate", "confidence": 0.72, "probabilities": {"moderate": 0.72}}
                else:
                    first = next(iter(qdef["criteria"].keys()))
                    answers[qid] = {"choice": first, "confidence": 0.81, "probabilities": {first: 0.81}}
            return {"model": "jev-1.13.0", "answers": answers}

        with (
            patch("app.ai.jev_provider.jev_credentials", return_value=("sk-test-key", "https://api.typesafe.ai/v1/systemone")),
            patch("app.ai.jev_provider._post_jev", side_effect=fake_post),
        ):
            p = JevProvider()
            ai = p.analyze(
                "My name is Asha Rao. Call 9876543210. He shouted at me yesterday.",
                reporter_type="third_party",
            )

        self.assertEqual(len(captured_states), 2)
        self.assertNotIn("Asha Rao", captured_states[0])
        self.assertNotIn("9876543210", captured_states[0])
        self.assertIn("Reporter type: third_party", captured_states[0])
        self.assertEqual(p.last_meta["jev_source"], "live")
        self.assertEqual(p.last_meta["jev_model"], "jev-1.13.0")
        self.assertEqual(len(p.last_meta["jev_answers"]), len(QUESTIONS_BATCH_1) + len(QUESTIONS_BATCH_2))
        # Risk engine score remains untouched by Jev answers
        score, level, _ = calculate_risk(ai)
        self.assertEqual(score, 0)
        self.assertEqual(level, "LOW")


if __name__ == "__main__":
    unittest.main()
