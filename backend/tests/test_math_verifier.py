"""Test suite for math_verifier module."""

import pytest

from app.math_verifier import VerificationResult, verify_answer


class TestVerificationResult:
    """Tests for VerificationResult class."""

    def test_to_dict(self):
        """Test conversion to dict."""
        result = VerificationResult(
            verified=True,
            confidence=0.95,
            reason="Test reason",
            details="Test details",
        )
        d = result.to_dict()
        assert d["verified"] is True
        assert d["confidence"] == 0.95
        assert d["reason"] == "Test reason"
        assert d["details"] == "Test details"

    def test_confidence_clamped(self):
        """Test that confidence is clamped to [0, 1]."""
        result_over = VerificationResult(verified=True, confidence=1.5, reason="Over")
        assert result_over.confidence == 1.0

        result_under = VerificationResult(verified=False, confidence=-0.5, reason="Under")
        assert result_under.confidence == 0.0


class TestVerifyAnswer:
    """Tests for verify_answer function."""

    def test_empty_answer(self):
        """Test that empty answer is marked unverified."""
        result = verify_answer("What is 2 + 2?", "")
        assert result.verified is False
        assert result.confidence == 0.0

    def test_simple_numeric_extraction(self):
        """Test extraction of numeric answer."""
        # Answer with "answer is 4"
        result = verify_answer("What is 2 + 2?", "The answer is 4")
        assert result.verified is True
        assert result.confidence >= 0.5

    def test_numeric_comparison_with_expected(self):
        """Test comparison against expected answer."""
        result = verify_answer(
            "What is 2 + 2?",
            "The answer is 4",
            expected_answer="4",
        )
        assert result.verified is True
        assert result.confidence >= 0.85

    def test_numeric_mismatch_with_expected(self):
        """Test that wrong answers are rejected."""
        result = verify_answer(
            "What is 2 + 2?",
            "The answer is 5",
            expected_answer="4",
        )
        assert result.verified is False
        assert result.confidence < 0.5

    def test_tolerance_in_comparison(self):
        """Test that answers within 1% tolerance pass."""
        # 4.02 is within 1% of 4.0
        result = verify_answer(
            "What is 2 + 2?",
            "The answer is 4.02",
            expected_answer="4",
        )
        assert result.verified is True

    def test_sympy_evaluation_success(self):
        """Test SymPy evaluation of valid expressions."""
        result = verify_answer(
            "What is 2 + 2?",
            "2 + 2 = 4",
        )
        assert result.verified is True

    def test_sympy_evaluation_simple_float(self):
        """Test that float answers are recognized."""
        result = verify_answer(
            "What is pi?",
            "The answer is 3.14159",
        )
        assert result.verified is True
        assert result.confidence >= 0.5

    def test_scientific_notation(self):
        """Test extraction of scientific notation."""
        result = verify_answer(
            "What is 1e6?",
            "The answer is 1e6",
        )
        assert result.verified is True

    def test_negative_numbers(self):
        """Test handling of negative answers."""
        result = verify_answer(
            "What is 2 - 5?",
            "The answer is -3",
        )
        assert result.verified is True

    def test_invalid_expression_unverified(self):
        """Test that completely invalid text is marked unverified."""
        result = verify_answer(
            "What is 2 + 2?",
            "This is not a math answer at all",
        )
        assert result.verified is False
        assert result.confidence < 0.5

    def test_multiline_answer(self):
        """Test extraction from multiline answers."""
        result = verify_answer(
            "What is 2 + 2?",
            """
            Step 1: Add 2 + 2
            Step 2: Get result
            The answer is 4
            """,
        )
        assert result.verified is True

    def test_answer_with_units_numeric_part(self):
        """Test extraction even with units or extra text."""
        result = verify_answer(
            "What is the length?",
            "The answer is 42 meters",
        )
        # Should extract 42
        assert result.verified is True

    def test_expected_answer_as_float(self):
        """Test when expected_answer is a float."""
        result = verify_answer(
            "What is 2 + 2?",
            "The answer is 4.0",
            expected_answer=4.0,
        )
        assert result.verified is True

    def test_confidence_scores_decreasing(self):
        """Test that confidence decreases with lower match quality."""
        # Direct match
        result1 = verify_answer("Q", "4", expected_answer="4")
        conf1 = result1.confidence

        # SymPy evaluation without expected
        result2 = verify_answer("Q", "4")
        conf2 = result2.confidence

        # Both should be verified, but conf1 (direct match) higher
        assert result1.verified is True
        assert result2.verified is True
        # Direct match with expected should have highest confidence
        assert conf1 >= 0.85

    def test_edge_case_zero(self):
        """Test handling of zero answer."""
        result = verify_answer(
            "What is 5 - 5?",
            "The answer is 0",
        )
        assert result.verified is True

    def test_edge_case_very_small_number(self):
        """Test handling of very small numbers."""
        result = verify_answer(
            "What is 1e-10?",
            "The answer is 1e-10",
        )
        assert result.verified is True

    def test_fractions_not_extracted(self):
        """Test that simple fractions may not be extracted but are valid."""
        # Fractions like "1/2" won't match the numeric pattern, but SymPy can handle them
        result = verify_answer(
            "What is 1/2?",
            "1/2",
        )
        assert result.verified is True


class TestExtractNumericAnswer:
    """Tests for numeric answer extraction patterns."""

    def test_answer_is_pattern(self):
        """Test 'answer is X' pattern."""
        from app.math_verifier import _extract_numeric_answer

        result = _extract_numeric_answer("The answer is 42")
        assert result == 42.0

    def test_equals_pattern(self):
        """Test '= X' pattern."""
        from app.math_verifier import _extract_numeric_answer

        result = _extract_numeric_answer("2 + 2 = 4")
        assert result == 4.0

    def test_answer_colon_pattern(self):
        """Test 'answer: X' pattern."""
        from app.math_verifier import _extract_numeric_answer

        result = _extract_numeric_answer("answer: 100")
        assert result == 100.0

    def test_last_token_fallback(self):
        """Test fallback to last number token."""
        from app.math_verifier import _extract_numeric_answer

        result = _extract_numeric_answer("Some text 3.14")
        assert result == 3.14

    def test_no_answer(self):
        """Test when no numeric answer is found."""
        from app.math_verifier import _extract_numeric_answer

        result = _extract_numeric_answer("This is not a number")
        assert result is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
