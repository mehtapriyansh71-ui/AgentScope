import ast
import operator
import re
from typing import Any, Optional

MAX_EXPRESSION_LENGTH = 250
MAX_AST_DEPTH = 15

_BIN_OPS = {
    ast.Add: (operator.add, "+"),
    ast.Sub: (operator.sub, "-"),
    ast.Mult: (operator.mul, "*"),
    ast.Div: (operator.truediv, "/"),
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


def _format_num(val: float) -> int | float:
    rounded = round(val, 8)
    if rounded.is_integer():
        return int(rounded)
    return round(rounded, 4)


def _eval_node(node: ast.AST, steps: Optional[list[str]] = None) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, steps)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculatorError("CALC_UNSUPPORTED_LITERAL", "Only numeric literals are allowed.")
        return float(node.value)

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise CalculatorError("CALC_UNSUPPORTED_OPERATOR", "Unsupported unary operator.")
        return op_fn(_eval_node(node.operand, steps))

    if isinstance(node, ast.BinOp):
        op_entry = _BIN_OPS.get(type(node.op))
        if op_entry is None:
            raise CalculatorError(
                "CALC_UNSUPPORTED_OPERATOR",
                f"Operator '{type(node.op).__name__}' is not allowed. Supported: +, -, *, /.",
            )
        op_fn, op_sym = op_entry
        left = _eval_node(node.left, steps)
        right = _eval_node(node.right, steps)
        if isinstance(node.op, ast.Div) and right == 0:
            raise CalculatorError("CALC_DIVISION_BY_ZERO", "Division by zero is undefined.")
        result = op_fn(left, right)
        if abs(result) > 1e15:
            raise CalculatorError("CALC_OVERFLOW", "Result exceeds safe numeric bounds.")
        if steps is not None:
            steps.append(f"{_format_num(left)} {op_sym} {_format_num(right)} = {_format_num(result)}")
        return result

    raise CalculatorError(
        "CALC_DISALLOWED_SYNTAX",
        f"Disallowed expression element '{type(node).__name__}'. Only basic arithmetic is supported.",
    )


def safe_eval_arithmetic_with_steps(expr: str) -> tuple[int | float, list[str]]:
    """Strictly evaluate an arithmetic expression via allowlisted AST and return (result, steps)."""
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

    steps: list[str] = []
    val = _eval_node(tree, steps)
    return _format_num(val), steps


def safe_eval_arithmetic(expr: str) -> int | float:
    """Strictly evaluate an arithmetic expression via an allowlisted AST."""
    val, _steps = safe_eval_arithmetic_with_steps(expr)
    return val


def _strip_trailing_instructions(text: str) -> str:
    # Remove trailing sentence(s) after an expression boundary, e.g. ". Show the intermediate calculations."
    stripped = re.sub(r"(?<=[0-9)])\s*[.?!]+\s+[A-Za-z].*$", "", text).strip()
    # Remove trailing comma/conjunction instructions like ", show steps" or "and show intermediate steps"
    stripped = re.sub(
        r"(?<=[0-9)])\s*(?:,|\band\b)\s*(?:show|explain|print|list|display|give)\b.*$",
        "",
        stripped,
        flags=re.IGNORECASE,
    ).strip()
    # Remove terminal sentence punctuation when preceded by digit or ')'
    stripped = re.sub(r"(?<=[0-9)])\s*[.?!]+$", "", stripped).strip()
    return stripped


def _scan_arithmetic_span(text: str) -> Optional[str]:
    """
    Scan text for a contiguous arithmetic expression containing parentheses/digits/operators.
    Preserves nested parentheses and rejects dates like YYYY-MM-DD.
    """
    # Match spans made of digits, decimals, operators (+ - * / % **), parens, and spaces
    # Must contain at least one binary operator between numbers/parens.
    candidates = re.finditer(r"[+\-]?(?:\(\s*)*\d+(?:\.\d+)?[0-9+\-*/%().\s]*", text)
    for m in candidates:
        raw = m.group(0).strip()
        # Trim trailing incomplete punctuation/dot/spaces
        raw = re.sub(r"(?<=[0-9)])\s*[.]+$", "", raw).strip()
        if not raw:
            continue
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            continue
        # Must include an arithmetic operator and at least two numbers or unbalanced parens
        if re.search(r"[+\-*/%]", raw) and (
            len(re.findall(r"\d+(?:\.\d+)?", raw)) >= 2 or "(" in raw or ")" in raw
        ):
            return raw
    return None


def _extract_arithmetic_candidate(task: str) -> Optional[str]:
    """
    Extract an arithmetic expression or suspicious code/math attempt from natural language.
    Handles leading instructions, colons, and trailing explanation requests.
    """
    stripped = task.strip()
    has_math_intent = bool(
        re.search(r"\b(calculate|compute|evaluate|eval|math|expression|result)\b", stripped, re.IGNORECASE)
    )

    # 1. If a colon separates lead-in prose from the expression (e.g. "Calculate the following expression: ...")
    if ":" in stripped and has_math_intent:
        before_colon, after_colon = stripped.split(":", 1)
        if not re.search(r"\b(discount|tax|each|licenses|items|units)\b", before_colon, re.IGNORECASE):
            cleaned_after = _strip_trailing_instructions(after_colon)
            if cleaned_after:
                # If the after-colon segment has clean arithmetic or a suspicious non-prose expression
                if re.fullmatch(r"[0-9+\-*/%().\s]+", cleaned_after):
                    return cleaned_after
                if re.search(r"(__import__|eval\s*\(|exec\s*\(|[a-zA-Z_]\w*\s*\()", cleaned_after):
                    return cleaned_after
                span = _scan_arithmetic_span(cleaned_after)
                if span is not None:
                    return span
                if re.search(r"[0-9+\-*/()]", cleaned_after):
                    return cleaned_after

    # 2. Strip common natural-language lead-in phrases without colons
    if has_math_intent:
        lead_stripped = re.sub(
            r"^(?:please\s+)?(?:calculate|compute|evaluate|what\s+is)"
            r"(?:\s+the\s+following(?:\s+expression)?)?"
            r"(?:\s+using\s+(?:the\s+)?calculator(?:\s+tool)?)?"
            r"\s*[:\-]?\s*",
            "",
            stripped,
            flags=re.IGNORECASE,
        ).strip()
        lead_stripped = _strip_trailing_instructions(lead_stripped)
        if lead_stripped and not re.search(
            r"\b(discount|tax|each|licenses|items|units)\b", lead_stripped, re.IGNORECASE
        ):
            if re.fullmatch(r"[0-9+\-*/%().\s]+", lead_stripped):
                return lead_stripped
            if re.search(r"(__import__|eval\s*\(|exec\s*\(|[a-zA-Z_]\w*\s*\()", lead_stripped):
                return lead_stripped
            # If natural-language words remain (e.g. "What is the value of (2 + 3) in total?"), scan span
            span = _scan_arithmetic_span(lead_stripped)
            if span is not None:
                return span
            if re.search(r"[0-9+\-*/()]", lead_stripped):
                return lead_stripped

    # 3. Direct arithmetic expression anywhere in the prompt (without explicit keyword)
    cleaned_full = _strip_trailing_instructions(stripped)
    span = _scan_arithmetic_span(cleaned_full)
    if span is not None:
        return span

    # 4. Catch malformed expressions like "5 + * 3" or "(2 + 3"
    if re.search(r"\d+\s*[+\-*/]\s*[+\-*/]\s*\d+", stripped) or (
        "(" in stripped and ")" not in stripped and re.search(r"\d+\s*[+\-*/]", stripped)
    ):
        return _strip_trailing_instructions(stripped)

    return None


def parse_and_execute_calculation(task: str) -> Optional[dict[str, Any]]:
    """
    Detect and safely execute a deterministic calculation from natural-language task text.
    Returns None if the prompt is not a calculation request.
    Raises CalculatorError if calculation was requested but invalid/unsafe/zero-division.
    """
    lower = task.lower().strip()

    # 1. Compound unit-price + discount + tax parser (generalized, NO hardcoded values)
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
        steps = [
            f"Subtotal: {_format_num(qty)} * {_format_num(unit_price)} = {_format_num(subtotal)}",
            f"Discount ({_format_num(disc_pct)}%): {_format_num(subtotal)} * {_format_num(disc_pct)}% = {_format_num(discount)}",
            f"Discounted subtotal: {_format_num(subtotal)} - {_format_num(discount)} = {_format_num(discounted_subtotal)}",
            f"Tax ({_format_num(tax_pct)}%): {_format_num(discounted_subtotal)} * {_format_num(tax_pct)}% = {_format_num(tax)}",
            f"Final total: {_format_num(discounted_subtotal)} + {_format_num(tax)} = {_format_num(total)}",
        ]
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
            "steps": steps,
        }

    # 2. Percentage-of expressions: "20% of 450", "What is 15% of 200?"
    pct_match = re.search(r"(-?\d+(?:\.\d+)?)\s*%\s*of\s*(-?\d+(?:\.\d+)?)", lower)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        val, steps = safe_eval_arithmetic_with_steps(f"({pct} / 100) * {base}")
        return {
            "kind": "percentage",
            "expression": f"{_format_num(pct)}% of {_format_num(base)}",
            "total": val,
            "steps": steps,
        }

    # 3. General AST-safe arithmetic expressions
    candidate = _extract_arithmetic_candidate(task)
    if candidate is not None:
        val, steps = safe_eval_arithmetic_with_steps(candidate)
        return {
            "kind": "arithmetic",
            "expression": candidate,
            "total": val,
            "steps": steps,
        }

    return None
