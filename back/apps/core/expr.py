"""A small, safe expression language for conditions, computed fields and rules. Never uses eval().

Syntax is a Python subset parsed with `ast` and walked by hand; anything not on the allow-list is refused
when the definition is saved:

    qty * price
    total > 10000 and customer.segment == "ent"
    status in ["submitted", "approved"]
    total * (1 - discount / 100) if discount else total
    order_date + days(30)
    coalesce(discount, 0)

Values: numbers are int or Decimal (never float), dates are `date`, texts `str`, booleans, lists and None.
None follows SQL rules: arithmetic with None gives None, comparisons with None are False (except == / !=).
`true`, `false` and `null` are accepted as well as Python's True / False / None.

    tree = compile_expr("qty * price", names={"qty", "price"})      # raises ExprError (with a message)
    value = evaluate(tree, {"qty": 3, "price": Decimal("2.5")})     # raises EvalError on runtime errors
"""

import ast
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone

MAX_LENGTH = 1000
MAX_NODES = 200
MAX_STEPS = 10_000
MAX_TEXT = 10_000
MAX_LOOKUPS = 20

CONSTANT_NAMES = {"true": True, "false": False, "null": None, "True": True, "False": False, "None": None}


class ExprError(ValueError):
    """The expression can't be accepted as a definition (syntax, forbidden construct, unknown name)."""


class EvalError(ValueError):
    """The expression failed while running (division by zero, wrong types)."""


class Ref:
    """A link field's value inside an expression: compares as the linked record's id, `customer.name`
    reads that record's field (loaded on first use through `loader(id) -> data dict`)."""

    __slots__ = ("id", "_loader", "_data")

    def __init__(self, record_id, loader):
        self.id = record_id
        self._loader = loader
        self._data = None

    def get(self, key):
        if self._data is None:
            self._data = self._loader(self.id) or {}
        return self._data.get(key)


# ---------------------------------------------------------------- functions


def _num(value):
    if value is None or isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool):
        raise EvalError("A yes/no value isn't a number.")
    if isinstance(value, str):
        try:
            number = Decimal(value.strip().replace(",", ""))
        except InvalidOperation as exc:
            raise EvalError(f"{value!r} isn't a number.") from exc
        if not number.is_finite():
            raise EvalError(f"{value!r} isn't a number.")
        return number
    raise EvalError("Expected a number.")


def _items(args):
    values = args[0] if len(args) == 1 and isinstance(args[0], list) else list(args)
    return [v for v in values if v is not None]


def _sum(*args):
    return sum((_num(v) for v in _items(args)), 0)


def _min(*args):
    values = _items(args)
    return min(values) if values else None


def _max(*args):
    values = _items(args)
    return max(values) if values else None


def _avg(*args):
    values = [_num(v) for v in _items(args)]
    return Decimal(sum(values)) / len(values) if values else None


def _round(value, places=0):
    value = _num(value)
    if value is None:
        return None
    places = int(_num(places))
    result = Decimal(value).quantize(Decimal(1).scaleb(-places), rounding="ROUND_HALF_UP")
    return int(result) if places <= 0 else result


def _date_part(part):
    def get(value):
        if value is None:
            return None
        value = _to_date(value)
        return getattr(value, part)

    return get


def _to_date(value):
    if isinstance(value, datetime):
        return timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError as exc:
            raise EvalError(f"{value!r} isn't a date.") from exc
    raise EvalError("Expected a date.")


def _text(fn):
    def call(value, *rest):
        if value is None:
            return None
        return fn(str(value), *[str(r) for r in rest])

    return call


def _concat(*args):
    text = "".join("" if a is None else _show(a) for a in args)
    if len(text) > MAX_TEXT:
        raise EvalError("The text is too long.")
    return text


def _show(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, Ref):
        return str(value.id)
    return str(value)


def _len(value):
    if value is None:
        return 0
    if isinstance(value, (str, list)):
        return len(value)
    raise EvalError("len() needs a text or a list.")


def _coalesce(*args):
    return next((a for a in args if a is not None and a != ""), None)


FUNCTIONS = {
    "len": (_len, "Length of a text or list"),
    "sum": (_sum, "Sum of numbers: sum(a, b, c) or sum(list)"),
    "min": (_min, "Smallest value"),
    "max": (_max, "Largest value"),
    "avg": (_avg, "Average of numbers"),
    "round": (_round, "round(value, places): business rounding (half up)"),
    "abs": (lambda v: None if v is None else abs(_num(v)), "Absolute value"),
    "coalesce": (_coalesce, "First value that isn't empty"),
    "today": (lambda: timezone.localdate(), "Today's date (server time zone)"),
    "now": (lambda: timezone.now(), "Current date and time"),
    "days": (lambda n: timedelta(days=int(_num(n) or 0)), "A number of days, to add to a date"),
    "year": (_date_part("year"), "Year of a date"),
    "month": (_date_part("month"), "Month of a date (1-12)"),
    "day": (_date_part("day"), "Day of the month"),
    "weekday": (lambda v: None if v is None else _to_date(v).isoweekday(), "Day of the week, Monday = 1"),
    "lower": (_text(str.lower), "Text in lower case"),
    "upper": (_text(str.upper), "Text in upper case"),
    "trim": (_text(str.strip), "Text without surrounding spaces"),
    "contains": (lambda v, part: False if v is None else (part in v if isinstance(v, list) else str(part).lower() in str(v).lower()), "Text or list contains a value"),
    "startswith": (lambda v, part: False if v is None else str(v).lower().startswith(str(part).lower()), "Text starts with"),
    "concat": (_concat, "Join values into one text"),
    "number": (_num, "Turn a text into a number"),
    "date": (lambda v: None if v is None else _to_date(v), "Turn a text (YYYY-MM-DD) into a date"),
}

# ---------------------------------------------------------------- compile (definition time)

_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv)
_CMPOPS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)
_ALLOWED = (
    ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.BinOp, ast.UnaryOp, ast.Not, ast.USub, ast.UAdd, ast.Compare,
    ast.Name, ast.Load, ast.Attribute, ast.Constant, ast.List, ast.Tuple, ast.Call, ast.IfExp, *_BINOPS, *_CMPOPS,
)


class Compiled:
    """A checked expression: the tree plus the names it reads ({"customer": {"segment"}, "qty": set()})."""

    __slots__ = ("source", "tree", "names")

    def __init__(self, source, tree, names):
        self.source = source
        self.tree = tree
        self.names = names


def compile_expr(source, names=None):
    """Parse and check an expression. `names` is {name: None | set of attributes | "any"}: what may be read.
    When `names` is None only syntax and constructs are checked."""
    if not isinstance(source, str) or not source.strip():
        raise ExprError("The expression is empty.")
    if len(source) > MAX_LENGTH:
        raise ExprError(f"Use at most {MAX_LENGTH} characters.")
    try:
        tree = ast.parse(source.strip(), mode="eval")
    except SyntaxError as exc:
        where = f" (column {exc.offset})" if exc.offset else ""
        raise ExprError(f"Syntax error{where}: {exc.msg}.") from exc

    count = 0
    used = {}
    for node in ast.walk(tree):
        count += 1
        if count > MAX_NODES:
            raise ExprError(f"The expression is too long (more than {MAX_NODES} parts).")
        if not isinstance(node, _ALLOWED):
            raise ExprError(f"{type(node).__name__} isn't allowed in expressions{_col(node)}.")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (str, int, float, bool, type(None))):
            raise ExprError(f"This kind of constant isn't allowed{_col(node)}.")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 500:
            raise ExprError("Texts in expressions can be at most 500 characters.")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                name = node.func.id if isinstance(node.func, ast.Name) else "this"
                raise ExprError(f"Unknown function {name!r}{_col(node)}. Available: {', '.join(sorted(FUNCTIONS))}.")
            if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
                raise ExprError(f"Call functions with plain values only{_col(node)}.")
        if isinstance(node, ast.Attribute):
            if not isinstance(node.value, ast.Name) or node.attr.startswith("_"):
                raise ExprError(f"Use one level of links only, like customer.name{_col(node)}.")
            used.setdefault(node.value.id, set()).add(node.attr)
        if isinstance(node, ast.Name) and node.id not in CONSTANT_NAMES:
            if any(isinstance(p, ast.Call) and p.func is node for p in ast.walk(tree)):
                continue  # the function name itself
            if node.id.startswith("_"):
                raise ExprError(f"Unknown name {node.id!r}.")
            used.setdefault(node.id, set())

    if names is not None:
        for name, attrs in used.items():
            if name not in names:
                raise ExprError(f"Unknown name {name!r}. Use a field key of this page.")
            allowed = names[name]
            if attrs and allowed != "any":
                if not allowed:
                    raise ExprError(f"{name!r} has no fields to read with a dot.")
                for attr in attrs - set(allowed):
                    raise ExprError(f"{name}.{attr}: the linked page has no field {attr!r}.")
    return Compiled(source, tree, used)


def _col(node):
    return f" (column {node.col_offset + 1})" if hasattr(node, "col_offset") else ""


def check(source, names=None):
    """compile_expr() that returns an error message instead of raising (None when fine)."""
    try:
        compile_expr(source, names)
    except ExprError as exc:
        return str(exc)
    return None


# ---------------------------------------------------------------- evaluate (run time)


class _Run:
    def __init__(self, env):
        self.env = env
        self.steps = 0

    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise EvalError("The expression took too many steps.")

    def value(self, node):
        self.tick()
        method = getattr(self, f"_{type(node).__name__}", None)
        if method is None:
            raise EvalError(f"{type(node).__name__} isn't allowed.")
        return method(node)

    def plain(self, node):
        value = self.value(node)
        return value.id if isinstance(value, Ref) else value

    def _Expression(self, node):  # noqa: N802
        return self.value(node.body)

    def _Constant(self, node):  # noqa: N802
        if isinstance(node.value, float):
            return Decimal(repr(node.value))
        return node.value

    def _Name(self, node):  # noqa: N802
        if node.id in CONSTANT_NAMES:
            return CONSTANT_NAMES[node.id]
        return _normalise(self.env.get(node.id))

    def _Attribute(self, node):  # noqa: N802
        base = self.env.get(node.value.id)
        if base is None:
            return None
        if isinstance(base, Ref):
            return _normalise(base.get(node.attr))
        if isinstance(base, dict):
            return _normalise(base.get(node.attr))
        raise EvalError(f"{node.value.id} has no fields.")

    def _List(self, node):  # noqa: N802
        return [self.plain(e) for e in node.elts]

    _Tuple = _List

    def _BoolOp(self, node):  # noqa: N802
        if isinstance(node.op, ast.And):
            result = True
            for e in node.values:
                result = self.plain(e)
                if not _truthy(result):
                    return False
            return True
        for e in node.values:
            if _truthy(self.plain(e)):
                return True
        return False

    def _UnaryOp(self, node):  # noqa: N802
        value = self.plain(node.operand)
        if isinstance(node.op, ast.Not):
            return not _truthy(value)
        if value is None:
            return None
        value = _num(value)
        return -value if isinstance(node.op, ast.USub) else value

    def _IfExp(self, node):  # noqa: N802
        return self.plain(node.body) if _truthy(self.plain(node.test)) else self.plain(node.orelse)

    def _Call(self, node):  # noqa: N802
        fn = FUNCTIONS[node.func.id][0]
        args = [self.plain(a) for a in node.args]
        try:
            result = fn(*args)
        except EvalError:
            raise
        except (TypeError, ValueError, InvalidOperation, ArithmeticError) as exc:
            raise EvalError(f"{node.func.id}() can't use these values.") from exc
        return result

    def _BinOp(self, node):  # noqa: N802
        left, right = self.plain(node.left), self.plain(node.right)
        if left is None or right is None:
            return None
        op = node.op
        if isinstance(left, str) and isinstance(right, str) and isinstance(op, ast.Add):
            if len(left) + len(right) > MAX_TEXT:
                raise EvalError("The text is too long.")
            return left + right
        if isinstance(left, str) or isinstance(right, str):
            # a number stored as text ("2.50" from a linked record) still counts; other text doesn't
            try:
                left, right = _num(left), _num(right)
            except EvalError as exc:
                raise EvalError("Use concat() to join text with other values.") from exc
        if isinstance(left, date) or isinstance(right, date):
            return _date_math(op, left, right)
        if isinstance(left, timedelta) or isinstance(right, timedelta):
            raise EvalError("Add days to a date, like order_date + days(30).")
        left, right = _num(left), _num(right)
        try:
            if isinstance(op, ast.Add):
                return left + right
            if isinstance(op, ast.Sub):
                return left - right
            if isinstance(op, ast.Mult):
                return left * right
            if right == 0:
                raise EvalError("Division by zero.")
            if isinstance(op, ast.Div):
                result = Decimal(left) / Decimal(right)
                return int(result) if result == result.to_integral_value() and isinstance(left, int) and isinstance(right, int) else result
            if isinstance(op, ast.FloorDiv):
                return left // right
            return left % right
        except (InvalidOperation, ArithmeticError) as exc:
            raise EvalError("The calculation failed.") from exc

    def _Compare(self, node):  # noqa: N802
        left = self.plain(node.left)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = self.plain(comparator)
            if not _compare(op, left, right):
                return False
            left = right
        return True


def _date_math(op, left, right):
    if isinstance(left, date) and isinstance(right, timedelta):
        return left + right if isinstance(op, ast.Add) else left - right if isinstance(op, ast.Sub) else _bad_date()
    if isinstance(left, timedelta) and isinstance(right, date) and isinstance(op, ast.Add):
        return right + left
    if isinstance(left, date) and isinstance(right, date) and isinstance(op, ast.Sub):
        return (_to_date(left) - _to_date(right)).days  # whole days between two dates
    return _bad_date()


def _bad_date():
    raise EvalError("Dates can only be added to days(n) or subtracted from each other.")


def _compare(op, left, right):
    if isinstance(op, (ast.In, ast.NotIn)):
        if right is None:
            found = False
        elif isinstance(right, list):
            found = left in right
        elif isinstance(right, str):
            found = left is not None and str(left) in right
        else:
            raise EvalError("'in' needs a list or a text on the right.")
        return found if isinstance(op, ast.In) else not found
    if isinstance(op, ast.Eq):
        return _same(left, right)
    if isinstance(op, ast.NotEq):
        return not _same(left, right)
    if left is None or right is None:
        return False
    left, right = _comparable(left, right)
    try:
        if isinstance(op, ast.Lt):
            return left < right
        if isinstance(op, ast.LtE):
            return left <= right
        if isinstance(op, ast.Gt):
            return left > right
        return left >= right
    except TypeError as exc:
        raise EvalError("These values can't be compared.") from exc


def _comparable(left, right):
    numeric = (int, Decimal)
    if isinstance(left, numeric) and isinstance(right, str):
        return left, _num(right)
    if isinstance(right, numeric) and isinstance(left, str):
        return _num(left), right
    if isinstance(left, date) and isinstance(right, str):
        return _to_date(left), _to_date(right)
    if isinstance(right, date) and isinstance(left, str):
        return _to_date(left), _to_date(right)
    if isinstance(left, datetime) != isinstance(right, datetime) and isinstance(left, date) and isinstance(right, date):
        return _to_date(left), _to_date(right)
    return left, right


def _same(left, right):
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, Decimal)) or isinstance(right, (int, Decimal)):
        try:
            return _num(left) == _num(right)
        except EvalError:
            return False
    if isinstance(left, date) or isinstance(right, date):
        try:
            return _comparable(left, right)[0] == _comparable(left, right)[1]
        except EvalError:
            return False
    return left == right


def _truthy(value):
    if value is None or value == "" or value == []:
        return False
    return bool(value)


def _normalise(value):
    if isinstance(value, float):
        return Decimal(repr(value))
    return value


def evaluate(compiled, env):
    """Run a compiled expression against `env` ({name: value}). Raises EvalError."""
    if isinstance(compiled, str):
        compiled = compile_expr(compiled)
    try:
        return _Run(env).value(compiled.tree)
    except RecursionError as exc:
        raise EvalError("The expression is nested too deeply.") from exc


def is_true(compiled, env):
    return _truthy(evaluate(compiled, env))


def describe():
    return [{"name": name, "help": spec[1]} for name, spec in FUNCTIONS.items()]
