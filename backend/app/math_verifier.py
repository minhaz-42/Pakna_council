"""
Math Answer Verifier

Validates numeric and symbolic math answers using SymPy.
Provides confidence scores and detailed reasoning for verification results.
Designed to fail gracefully—never crashes, always logs.
"""

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


class VerificationResult:
    """Result of a verification attempt."""

    def __init__(self, verified: bool, confidence: float, reason: str, details: str = ""):
        """
        Args:
            verified: Whether the answer passed validation.
            confidence: Confidence score (0.0 to 1.0).
            reason: Human-readable reason for the result.
            details: Additional debug/error details.
        """
        self.verified = verified
        self.confidence = max(0.0, min(1.0, confidence))  # Clamp to [0, 1]
        self.reason = reason
        self.details = details

    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "verified": self.verified,
            "confidence": round(self.confidence, 2),
            "reason": self.reason,
            "details": self.details if self.details else None,
        }


def _extract_numeric_answer(text: str) -> float | None:
    """
    Attempt to extract the final numeric answer from response text.

    Looks for patterns like:
    - "The answer is 42"
    - "= 42"
    - Standalone number on a line
    - "answer: 42"

    Returns:
        Parsed float or None if no clear numeric answer found.
    """
    if not isinstance(text, str) or not text.strip():
        return None

    text = text.strip()

    # Try common patterns: "answer is X", "= X", "answer: X"
    for pattern in [
        r"answer\s+is\s+([-+]?[\d.]+(?:[eE][-+]?\d+)?)",
        r"answer[:\s]*\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)",
        r"=\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)",
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass

    # Try extracting the last standalone number-like token
    tokens = text.split()
    for token in reversed(tokens):
        try:
            return float(token)
        except ValueError:
            pass

    return None


def _try_sympy_evaluation(expression: str) -> tuple[bool, float | None, str]:
    """
    Attempt to evaluate a mathematical expression using SymPy.

    Returns:
        (success: bool, result: float | None, error_msg: str)
    """
    try:
        import sympy as sp

        # Parse and evaluate the expression
        expr = sp.sympify(expression, rational=True)
        result = float(expr.evalf())
        return True, result, ""
    except Exception as e:
        return False, None, str(e)


def verify_answer(
    question: str,
    final_answer: str,
    expected_answer: str | None = None,
) -> VerificationResult:
    """
    Verify a math answer using heuristics and SymPy evaluation.

    Strategy:
    1. Extract numeric answer from final_answer text.
    2. If expected_answer is provided, compare numerically (within tolerance).
    3. Otherwise, attempt SymPy evaluation to check syntactic correctness.
    4. Return confidence based on match quality or evaluation success.

    Args:
        question: The original math question.
        final_answer: The model's final answer text.
        expected_answer: (Optional) known correct answer for validation.

    Returns:
        VerificationResult with verified bool, confidence, and reason.
    """
    if not isinstance(final_answer, str) or not final_answer.strip():
        return VerificationResult(
            verified=False,
            confidence=0.0,
            reason="Empty or invalid answer text.",
        )

    final_answer = final_answer.strip()

    # Step 1: Extract numeric answer from final_answer
    extracted = _extract_numeric_answer(final_answer)

    # Step 2: If expected_answer is provided, compare
    if expected_answer is not None:
        try:
            expected_num = float(expected_answer) if isinstance(expected_answer, str) else expected_answer
        except (ValueError, TypeError):
            # Can't parse expected answer; fall back to SymPy evaluation
            expected_num = None

        if extracted is not None and expected_num is not None:
            # Numeric comparison with 1% tolerance
            tolerance = max(abs(expected_num * 0.01), 1e-6)
            if abs(extracted - expected_num) <= tolerance:
                return VerificationResult(
                    verified=True,
                    confidence=0.95,
                    reason=f"Extracted answer {extracted} matches expected {expected_num} (within tolerance).",
                )
            else:
                return VerificationResult(
                    verified=False,
                    confidence=0.1,
                    reason=f"Extracted answer {extracted} does not match expected {expected_num}.",
                )

    # Step 3: Try SymPy evaluation for syntactic correctness
    if extracted is not None:
        # The extracted number is a valid float; that's a good sign
        success, sym_result, sym_error = _try_sympy_evaluation(str(extracted))
        if success:
            return VerificationResult(
                verified=True,
                confidence=0.85,
                reason=f"Answer {extracted} is syntactically valid and evaluates successfully.",
            )

    # Step 4: Try evaluating the final answer directly as an expression
    success, sym_result, sym_error = _try_sympy_evaluation(final_answer)
    if success and sym_result is not None:
        return VerificationResult(
            verified=True,
            confidence=0.75,
            reason=f"Answer evaluates to {sym_result:.4f} (SymPy evaluation successful).",
        )
    elif success:
        # Expression evaluated but returned None or symbolic result
        return VerificationResult(
            verified=True,
            confidence=0.65,
            reason="Answer is a valid mathematical expression (symbolic).",
        )

    # Step 5: Fallback — answer has issues but is not empty
    if extracted is not None:
        return VerificationResult(
            verified=True,
            confidence=0.5,
            reason=f"Answer contains numeric value {extracted}, but evaluation inconclusive.",
        )

    return VerificationResult(
        verified=False,
        confidence=0.2,
        reason="Could not extract or validate answer. Check format.",
        details=f"SymPy error: {sym_error}" if sym_error else "No numeric answer detected.",
    )


def log_verification(
    question: str,
    answer: str,
    result: VerificationResult,
    logger_instance: logging.Logger = logger,
) -> None:
    """Log verification result for auditing."""
    status = "VERIFIED" if result.verified else "UNVERIFIED"
    logger_instance.info(
        f"{status} | Q: {question[:60]}... | A: {answer[:60]}... | Confidence: {result.confidence:.2f} | Reason: {result.reason}"
    )
