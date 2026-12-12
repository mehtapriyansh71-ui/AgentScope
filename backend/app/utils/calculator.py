import ast
import operator
import re
from typing import Any, Optional

MAX_EXPRESSION_LENGTH = 250
MAX_AST_DEPTH = 15

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class CalculatorError(ValueError):
    """Raised when an arithmetic expression is unsafe, malformed, or invalid."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ast_depth(node: ast.AST) -> int:
    children = list(ast.iter_child_nodes(node))
    if not children:
        return 1
    return 1 + max(_ast_depth(c) for c in children)


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculatorError("CALC_UNSUPPORTED_LITERAL", "Only numeric literals are allowed.")
        return float(node.value)

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise CalculatorError("CALC_UNSUPPORTED_OPERATOR", "Unsupported unary operator.")
        return op_fn(_eval_node(node.operand))

    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise CalculatorError(
                "CALC_UNSUPPORTED_OPERATOR",
                f"Operator '{type(node.op).__name__}' is not allowed. Supported: +, -, *, /.",
            )
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Div) and right == 0:
            raise CalculatorError("CALC_DIVISION_BY_ZERO", "Division by zero is undefined.")
        result = op_fn(left, right)
        if abs(result) > 1e15:
            raise CalculatorError("CALC_OVERFLOW", "Result exceeds safe numeric bounds.")
        return result

    raise CalculatorError(
        "CALC_DISALLOWED_SYNTAX",
        f"Disallowed expression element '{type(node).__name__}'. Only basic arithmetic is supported.",
    )


def _format_num(val: float) -> int | float:
    rounded = round(val, 8)
    if rounded.is_integer():
        return int(rounded)
    return round(rounded, 4)


def safe_eval_arithmetic(expr: str) -> int | float:
    """Strictly evaluate an arithmetic expression via an allowlisted AST."""
    cleaned = (expr or "").strip()
    if not cleaned:
        raise CalculatorError("CALC_EMPTY_EXPRESSION", "Arithmetic expression is empty.")
    if len(cleaned) > MAX_EXPRESSION_LENGTH:
        raise CalculatorError(
            "CALC_TOO_LONG",
            f"Expression exceeds maximum length of {MAX_EXPRESSION_LENGTH} characters.",
        )

    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise CalculatorError("CALC_SYNTAX_ERROR", f"Malformed arithmetic expression: {exc.msg}.") from exc

    if _ast_depth(tree) > MAX_AST_DEPTH:
        raise CalculatorError(
            "CALC_TOO_DEEP",
            f"Expression nesting exceeds maximum depth of {MAX_AST_DEPTH}.",
        )

    val = _eval_node(tree)
    return _format_num(val)


def _extract_arithmetic_candidate(task: str) -> Optional[str]:
    """
    Extract an arithmetic expression or code/function-like attempt if the prompt
    explicitly asks for a calculation or contains arithmetic syntax.
    """
    stripped = task.strip()

    # Reject obvious injection attempts like __import__('os') or eval(...) when math intent exists
    if re.search(r"\b(calculate|compute|evaluate|eval|math)\b", stripped, re.IGNORECASE):
        after_kw = re.sub(
            r"^(?:please\s+)?(?:calculate|compute|evaluate|what\s+is)\s*[:\-]?\s*",
            "",
            stripped,
            flags=re.IGNORECASE,
        ).rstrip("?.! ")
        if after_kw and not re.search(r"\b(discount|tax|each|licenses|items|units|of)\b", after_kw, re.IGNORECASE):
            # If it contains digits, parens, operators, or suspicious identifiers/calls
            if re.search(r"[0-9+\-*/()]", after_kw):
                return after_kw

    # Direct arithmetic expression (including nested parens, unary minus, decimals)
    expr_match = re.search(
        r"(?:^|[:=\s])([+\-]?(?:\(\s*)*\d+(?:\.\d+)?(?:\s*\))?(?:\s*[+\-*/%]\s*[+\-]?(?:\(\s*)*\d+(?:\.\d+)?(?:\s*\))*)+)",
        stripped,
    )
    if expr_match:
        candidate = expr_match.group(1).strip()
        # Ensure we didn't match a date like 2026-12-13 unless it's clearly math
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            return candidate

    # Catch malformed operator sequences like "5 + * 3" or "(2 + 3"
    if re.search(r"\d+\s*[+\-*/]\s*[+\-*/]\s*\d+", stripped) or (
        "(" in stripped and ")" not in stripped and re.search(r"\d+\s*[+\-*/]", stripped)
    ):
        cleaned = re.sub(
            r"^(?:please\s+)?(?:calculate|compute|what\s+is)\s*",
            "",
            stripped,
            flags=re.IGNORECASE,
        ).rstrip("?.! ")
        return cleaned

    return None


def parse_and_execute_calculation(task: str) -> Optional[dict[str, Any]]:
    """
    Detect and safely execute a deterministic calculation from natural-language task text.
    Returns None if the prompt is not a calculation request.
    Raises CalculatorError if calculation was requested but invalid/unsafe/zero-division.
    """
    lower = task.lower().strip()

    # 1. Compound unit-price + discount + tax parser (generalized, NO hardcoded values)
    # Example: "Calculate the final invoice total for 40 licenses at $25 each with a 15% volume discount and 8% sales tax applied after the discount."
    unit_match = re.search(
        r"(\d+(?:\.\d+)?)\s+(?:[a-z]+\s+){0,2}at\s+\$?(\d+(?:\.\d+)?)\s*(?:each|per\s+[a-z]+)?",
        lower,
    )
    if unit_match and ("discount" in lower or "tax" in lower):
        qty = float(unit_match.group(1))
        unit_price = float(unit_match.group(2))
        disc_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:volume\s+|bulk\s+)?discount", lower)
        tax_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:sales\s+)?tax", lower)
        if not disc_match and "discount" in lower:
            raise CalculatorError(
                "CALC_AMBIGUOUS_COMPOUND",
                "Discount percentage was not clearly specified for compound calculation.",
            )
        if not tax_match and "tax" in lower:
            raise CalculatorError(
                "CALC_AMBIGUOUS_COMPOUND",
                "Tax percentage was not clearly specified for compound calculation.",
            )
        disc_pct = float(disc_match.group(1)) if disc_match else 0.0
        tax_pct = float(tax_match.group(1)) if tax_match else 0.0
        if "before discount" in lower or "pre-discount" in lower:
            raise CalculatorError(
                "CALC_AMBIGUOUS_COMPOUND",
                "Tax-before-discount ordering is unsupported; specify discount-then-tax.",
            )

        subtotal = round(qty * unit_price, 2)
        discount = round(subtotal * (disc_pct / 100.0), 2)
        discounted_subtotal = round(subtotal - discount, 2)
        tax = round(discounted_subtotal * (tax_pct / 100.0), 2)
        total = round(discounted_subtotal + tax, 2)
        return {
            "kind": "compound_invoice",
            "expression": (
                f"({qty:g} * {unit_price:g}) -> subtotal {subtotal:g}, "
                f"-{disc_pct:g}% ({discount:g}) -> {discounted_subtotal:g}, "
                f"+{tax_pct:g}% tax ({tax:g}) -> {total:g}"
            ),
            "subtotal": _format_num(subtotal),
            "discount_pct": _format_num(disc_pct),
            "discount": _format_num(discount),
            "discounted_subtotal": _format_num(discounted_subtotal),
            "tax_pct": _format_num(tax_pct),
            "tax": _format_num(tax),
            "total": _format_num(total),
        }

    # 2. Percentage-of expressions: "20% of 450", "What is 15% of 200?", "Calculate 12.5% of 80"
    pct_match = re.search(r"(-?\d+(?:\.\d+)?)\s*%\s*of\s*(-?\d+(?:\.\d+)?)", lower)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        val = safe_eval_arithmetic(f"({pct} / 100) * {base}")
        return {
            "kind": "percentage",
            "expression": f"{_format_num(pct)}% of {_format_num(base)}",
            "total": val,
        }

    # 3. General AST-safe arithmetic expressions
    candidate = _extract_arithmetic_candidate(task)
    if candidate is not None:
        val = safe_eval_arithmetic(candidate)
        return {
            "kind": "arithmetic",
            "expression": candidate,
            "total": val,
        }

    return None
