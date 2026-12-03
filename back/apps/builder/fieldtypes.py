"""The single source of truth for field types and validators.

Each field type says which validators it accepts and how a raw value from the browser is turned into the
value we store (clean). The page builder UI is generated from describe() (GET /api/builder/schema/), the
builder serializers use check_definition() to refuse broken configurations, and the records app uses
clean_value() + run_validators() on every save. To add a validator: add it to VALIDATORS, list it on the
types that support it, and handle it in run_validators(). The frontend picks it up from the schema.
"""

import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import EmailValidator, URLValidator
from django.utils import timezone
from django.utils.dateparse import parse_datetime

# hard limits no configuration can lift (keeps rows small and regexes cheap)
TEXT_HARD_MAX = 255
TEXTAREA_HARD_MAX = 10_000
PATTERN_MAX = 300
INTEGER_LIMIT = 2**53 - 1  # largest integer a browser can hold exactly
DECIMAL_MAX_DIGITS = 20
MAX_OPTIONS = 200

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]+\.)+[a-z]{2,}$")


class FieldError(ValueError):
    """A value or a definition is not acceptable; the message is shown to the user."""


# ---------------------------------------------------------------- validators

# kind tells the builder UI which input to draw and check_definition() how to check the setting
VALIDATORS = {
    "min_length": {"label": "Minimum length", "kind": "int", "help": "Fewest characters allowed."},
    "max_length": {"label": "Maximum length", "kind": "int", "help": "Most characters allowed."},
    "pattern": {"label": "Pattern (regular expression)", "kind": "regex", "help": "The whole value must match, e.g. ^[A-Z]{3}-\\d{4}$"},
    "pattern_message": {"label": "Pattern error message", "kind": "string", "help": "Shown when the pattern doesn't match."},
    "min_value": {"label": "Minimum value", "kind": "number", "help": ""},
    "max_value": {"label": "Maximum value", "kind": "number", "help": ""},
    "decimal_places": {"label": "Decimal places (max)", "kind": "int", "help": "e.g. 2 for money."},
    "min_date": {"label": "Earliest date", "kind": "date", "help": ""},
    "max_date": {"label": "Latest date", "kind": "date", "help": ""},
    "no_past": {"label": "Not in the past", "kind": "bool", "help": "Today or later."},
    "no_future": {"label": "Not in the future", "kind": "bool", "help": "Today or earlier."},
    "allowed_domains": {"label": "Allowed email domains", "kind": "list", "help": "Comma separated, e.g. company.com"},
    "min_choices": {"label": "Minimum choices", "kind": "int", "help": ""},
    "max_choices": {"label": "Maximum choices", "kind": "int", "help": ""},
    "must_be_true": {"label": "Must be checked", "kind": "bool", "help": "e.g. accepting terms."},
    "unique": {"label": "Unique on this page", "kind": "bool", "help": "No two records may share this value."},
    "max_files": {"label": "Maximum files", "kind": "int", "help": "How many files one record may hold."},
    "max_size_mb": {"label": "Maximum size per file (MB)", "kind": "int", "help": "Up to the server limit."},
    "allowed_extensions": {"label": "Allowed file types", "kind": "extensions", "help": "Comma separated, e.g. pdf, jpg, png. Empty = common office and image files."},
}

# files people may upload when a field doesn't say otherwise (never html / svg / scripts)
DEFAULT_EXTENSIONS = ["pdf", "png", "jpg", "jpeg", "webp", "gif", "txt", "csv", "xlsx", "xls", "docx", "doc", "odt", "ods", "zip"]
FORBIDDEN_EXTENSIONS = {"html", "htm", "svg", "xhtml", "js", "mjs", "exe", "bat", "cmd", "sh", "php", "py", "jar", "msi", "com", "scr"}

TYPES = {
    "text": {"label": "Text", "validators": ["min_length", "max_length", "pattern", "pattern_message", "unique"]},
    "textarea": {"label": "Long text", "validators": ["min_length", "max_length"]},
    "email": {"label": "Email", "validators": ["max_length", "allowed_domains", "unique"]},
    "url": {"label": "Web address", "validators": ["max_length", "unique"]},
    "phone": {"label": "Phone", "validators": ["unique"]},
    "integer": {"label": "Whole number", "validators": ["min_value", "max_value", "unique"]},
    "decimal": {"label": "Decimal / money", "validators": ["min_value", "max_value", "decimal_places", "unique"]},
    "date": {"label": "Date", "validators": ["min_date", "max_date", "no_past", "no_future", "unique"]},
    "datetime": {"label": "Date and time", "validators": ["no_past", "no_future"]},
    "boolean": {"label": "Checkbox", "validators": ["must_be_true"]},
    "select": {"label": "Dropdown", "validators": [], "options": True},
    "multiselect": {"label": "Multiple choice", "validators": ["min_choices", "max_choices"], "options": True},
    "reference": {"label": "Link to another page", "validators": ["unique"], "reference": True},
    "user": {"label": "Person (user)", "validators": []},
    "file": {"label": "Files / photos", "validators": ["max_files", "max_size_mb", "allowed_extensions"]},
    "computed": {"label": "Calculated (formula)", "validators": ["decimal_places"], "computed": True},
    "rollup": {"label": "Summary of linked records", "validators": ["decimal_places"], "computed": True, "rollup": True},
}

ROLLUP_AGGREGATES = ["count", "sum", "min", "max", "avg"]
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# what a computed field's formula produces; it is stored like a field of that type
RESULT_TYPES = ["decimal", "integer", "text", "date", "boolean"]

FILTERABLE = {"select", "boolean", "reference", "user"}  # ?field.<key>=value on the records list
NUMERIC = {"integer", "decimal"}


def describe():
    """What the builder UI needs to render its editors."""
    return {
        "types": [
            {
                "value": name,
                "label": spec["label"],
                "validators": spec["validators"],
                "needs_options": bool(spec.get("options")),
                "needs_reference": bool(spec.get("reference")),
                "computed": bool(spec.get("computed")),
                "rollup": bool(spec.get("rollup")),
            }
            for name, spec in TYPES.items()
        ],
        "validators": [{"name": name, **spec} for name, spec in VALIDATORS.items()],
        "result_types": RESULT_TYPES,
        "rollup_aggregates": ROLLUP_AGGREGATES,
        "limits": {"text_max": TEXT_HARD_MAX, "textarea_max": TEXTAREA_HARD_MAX, "pattern_max": PATTERN_MAX, "max_options": MAX_OPTIONS},
    }


# ---------------------------------------------------------------- definitions (builder side)


def _as_int(name, value, low=0, high=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise FieldError(f"{VALIDATORS[name]['label']} must be a whole number.")
    if value < low or (high is not None and value > high):
        raise FieldError(f"{VALIDATORS[name]['label']} must be between {low} and {high}." if high is not None else f"{VALIDATORS[name]['label']} must be at least {low}.")
    return value


def _as_number(name, value):
    if isinstance(value, bool):
        raise FieldError(f"{VALIDATORS[name]['label']} must be a number.")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise FieldError(f"{VALIDATORS[name]['label']} must be a number.") from exc
    if not number.is_finite():
        raise FieldError(f"{VALIDATORS[name]['label']} must be a number.")
    return float(number) if number != number.to_integral_value() else int(number)


def check_definition(field_type, validators, options):
    """Validate and normalise a field's configuration. Returns (validators, options) or raises FieldError
    with a message, or a dict {"validators" | "options": message}."""
    if field_type not in TYPES:
        raise FieldError(f"Unknown field type {field_type!r}.")
    spec = TYPES[field_type]
    validators = validators or {}
    if not isinstance(validators, dict):
        raise FieldError({"validators": "Must be an object of validator settings."})

    allowed = set(spec["validators"])
    clean = {}
    for name, value in validators.items():
        if name not in allowed:
            raise FieldError({"validators": f"{name!r} can't be used on a {spec['label'].lower()} field."})
        if value in (None, "", False, []):
            continue  # "off"
        kind = VALIDATORS[name]["kind"]
        try:
            if kind == "int":
                high = TEXTAREA_HARD_MAX if field_type == "textarea" else TEXT_HARD_MAX
                high = {"decimal_places": 10, "min_choices": MAX_OPTIONS, "max_choices": MAX_OPTIONS, "max_files": 50, "max_size_mb": 100}.get(name, high)
                clean[name] = _as_int(name, value, 1 if name == "max_length" else 0, high)
            elif kind == "number":
                clean[name] = _as_number(name, value)
            elif kind == "bool":
                if value is not True:
                    raise FieldError(f"{VALIDATORS[name]['label']} must be true or false.")
                clean[name] = True
            elif kind == "string":
                if not isinstance(value, str) or len(value) > 200:
                    raise FieldError(f"{VALIDATORS[name]['label']} must be text of up to 200 characters.")
                clean[name] = value.strip()
            elif kind == "regex":
                if not isinstance(value, str) or len(value) > PATTERN_MAX:
                    raise FieldError(f"The pattern must be text of up to {PATTERN_MAX} characters.")
                try:
                    re.compile(value)
                except re.error as exc:
                    raise FieldError(f"The pattern is not a valid regular expression: {exc}.") from exc
                clean[name] = value
            elif kind == "date":
                try:
                    clean[name] = date.fromisoformat(str(value)).isoformat()
                except ValueError as exc:
                    raise FieldError(f"{VALIDATORS[name]['label']} must be a date (YYYY-MM-DD).") from exc
            elif kind == "extensions":
                items = value if isinstance(value, list) else str(value).split(",")
                items = sorted({str(i).strip().lower().lstrip(".") for i in items if str(i).strip()})
                for item in items:
                    if not re.fullmatch(r"[a-z0-9]{1,10}", item):
                        raise FieldError(f"{item!r} is not a file extension.")
                    if item in FORBIDDEN_EXTENSIONS:
                        raise FieldError(f".{item} files can't be uploaded (they could run code in a browser).")
                if items:
                    clean[name] = items
            elif kind == "list":
                items = value if isinstance(value, list) else str(value).split(",")
                items = [str(i).strip().lower().lstrip("@") for i in items if str(i).strip()]
                for item in items:
                    if not DOMAIN_RE.match(item):
                        raise FieldError(f"{item!r} is not a domain name.")
                if items:
                    clean[name] = items
        except FieldError as exc:
            raise FieldError({"validators": str(exc)}) from exc

    for low, high in (("min_length", "max_length"), ("min_value", "max_value"), ("min_date", "max_date"), ("min_choices", "max_choices")):
        if low in clean and high in clean and clean[low] > clean[high]:
            raise FieldError({"validators": f"{VALIDATORS[low]['label']} is larger than {VALIDATORS[high]['label'].lower()}."})
    if clean.get("no_past") and clean.get("no_future"):
        raise FieldError({"validators": "Pick either 'not in the past' or 'not in the future', not both."})
    if "pattern_message" in clean and "pattern" not in clean:
        del clean["pattern_message"]

    clean_options = []
    if spec.get("options"):
        if not isinstance(options, list) or not options:
            raise FieldError({"options": "Add at least one option."})
        if len(options) > MAX_OPTIONS:
            raise FieldError({"options": f"At most {MAX_OPTIONS} options."})
        seen = set()
        for item in options:
            if isinstance(item, str):
                item = {"value": item, "label": item}
            if not isinstance(item, dict):
                raise FieldError({"options": "Each option needs a value and a label."})
            value = str(item.get("value", "")).strip()
            label = str(item.get("label") or value).strip()
            if not value or len(value) > 100 or len(label) > 100:
                raise FieldError({"options": "Option values and labels must be 1 to 100 characters."})
            if value in seen:
                raise FieldError({"options": f"The option {value!r} is listed twice."})
            seen.add(value)
            clean_options.append({"value": value, "label": label})
        if "max_choices" in clean and clean["max_choices"] > len(clean_options):
            raise FieldError({"validators": "Maximum choices is larger than the number of options."})
    return clean, clean_options


# ---------------------------------------------------------------- values (records side)


def is_empty(value):
    return value is None or value == "" or value == []


def clean_value(field_type, value, options=()):
    """Turn what the browser sent into the stored value. Empty -> None. Raises FieldError."""
    if field_type == "boolean":
        if value in (None, ""):
            return False
        if not isinstance(value, bool):
            raise FieldError("Must be true or false.")
        return value
    if is_empty(value):
        return None

    if field_type in ("text", "textarea", "email", "url", "phone"):
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise FieldError("Must be text.")
        text = str(value).strip()
        if field_type == "text":
            text = " ".join(text.split())  # one line, single spaces
        if not text:
            return None
        hard = TEXTAREA_HARD_MAX if field_type == "textarea" else TEXT_HARD_MAX
        if len(text) > hard:
            raise FieldError(f"Use at most {hard} characters.")
        if field_type == "email":
            try:
                EmailValidator()(text)
            except DjangoValidationError as exc:
                raise FieldError("Enter a valid email address.") from exc
            local, _, domain = text.rpartition("@")
            return f"{local}@{domain.lower()}"
        if field_type == "url":
            try:
                URLValidator(schemes=["http", "https"])(text)
            except DjangoValidationError as exc:
                raise FieldError("Enter a valid web address starting with http:// or https://.") from exc
        if field_type == "phone":
            text = re.sub(r"[\s\-().]", "", text)
            if not PHONE_RE.match(text):
                raise FieldError("Enter a phone number with 7 to 15 digits, optionally starting with +.")
        return text

    if field_type == "integer":
        if isinstance(value, bool):
            raise FieldError("Enter a whole number.")
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise FieldError("Enter a whole number.") from exc
        if not number.is_finite() or number != number.to_integral_value():
            raise FieldError("Enter a whole number.")
        number = int(number)
        if abs(number) > INTEGER_LIMIT:
            raise FieldError("This number is too large.")
        return number

    if field_type == "decimal":
        if isinstance(value, bool):
            raise FieldError("Enter a number.")
        try:
            number = Decimal(str(value).strip().replace(",", ""))
        except InvalidOperation as exc:
            raise FieldError("Enter a number.") from exc
        if not number.is_finite():
            raise FieldError("Enter a number.")
        if len(number.as_tuple().digits) > DECIMAL_MAX_DIGITS:
            raise FieldError(f"Use at most {DECIMAL_MAX_DIGITS} digits.")
        # stored as a string so no precision is lost in JSON ("1250.50")
        return format(number.normalize(), "f")

    if field_type == "date":
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError as exc:
            raise FieldError("Enter a date as YYYY-MM-DD.") from exc

    if field_type == "datetime":
        parsed = parse_datetime(str(value)) if isinstance(value, str) else None
        if parsed is None:
            raise FieldError("Enter a date and time.")
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed)
        return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")

    if field_type == "select":
        value = str(value)
        if value not in {o["value"] for o in options}:
            raise FieldError("Pick one of the listed options.")
        return value

    if field_type == "multiselect":
        if not isinstance(value, list):
            raise FieldError("Pick options from the list.")
        allowed = [o["value"] for o in options]
        picked = {str(v) for v in value}
        if not picked <= set(allowed):
            raise FieldError("Pick options from the list.")
        return [v for v in allowed if v in picked]  # stable order, no duplicates

    if field_type == "user":
        if isinstance(value, bool):
            raise FieldError("Pick a person.")
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise FieldError("Pick a person.") from exc

    if field_type == "file":
        if not isinstance(value, list):
            raise FieldError("Upload files with the file button.")
        ids = []
        for item in value:
            item = str(item).lower()
            if not UUID_RE.match(item):
                raise FieldError("Upload files with the file button.")
            if item not in ids:
                ids.append(item)
        return ids or None

    if field_type == "reference":
        if isinstance(value, bool):
            raise FieldError("Pick a record.")
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise FieldError("Pick a record.") from exc

    raise FieldError(f"Unknown field type {field_type!r}.")


def coerce_result(result_type, value, validators=None):
    """Turn what a formula returned into the stored value of a computed field. Raises FieldError."""
    from apps.core.expr import EvalError, _num  # noqa: PLC0415 (expr imports nothing from here)

    if value is None or value == "":
        return False if result_type == "boolean" else None
    try:
        if result_type == "boolean":
            return bool(value)
        if result_type == "text":
            text = value if isinstance(value, str) else format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)
            return text[:TEXT_HARD_MAX]
        if result_type == "date":
            if isinstance(value, datetime):
                value = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
            if isinstance(value, date):
                return value.isoformat()
            return date.fromisoformat(str(value)[:10]).isoformat()
        number = Decimal(_num(value))
        if result_type == "integer":
            number = number.quantize(Decimal(1), rounding="ROUND_HALF_UP")
            if abs(number) > INTEGER_LIMIT:
                raise FieldError("The result is too large.")
            return int(number)
        places = (validators or {}).get("decimal_places")
        if places is not None:
            number = number.quantize(Decimal(1).scaleb(-places), rounding="ROUND_HALF_UP")
        if len(number.as_tuple().digits) > DECIMAL_MAX_DIGITS:
            raise FieldError("The result has too many digits.")
        return format(number if places is not None else number.normalize(), "f")
    except (EvalError, InvalidOperation, ValueError, TypeError) as exc:
        raise FieldError(f"The formula gave a value that isn't a {result_type}.") from exc


def _to_date(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).date() if "T" in text else date.fromisoformat(text)


def run_validators(field_type, value, validators):
    """Check a cleaned, non-empty value against the field's validators (except `unique`, which needs the DB)."""
    v = validators
    if field_type in ("text", "textarea", "email", "url"):
        if "min_length" in v and len(value) < v["min_length"]:
            raise FieldError(f"Use at least {v['min_length']} characters.")
        if "max_length" in v and len(value) > v["max_length"]:
            raise FieldError(f"Use at most {v['max_length']} characters.")
        if "pattern" in v and not re.fullmatch(v["pattern"], value):
            raise FieldError(v.get("pattern_message") or "The value doesn't have the expected format.")
        if "allowed_domains" in v:
            domain = value.rpartition("@")[2]
            if not any(domain == d or domain.endswith("." + d) for d in v["allowed_domains"]):
                raise FieldError(f"Use an address at {', '.join(v['allowed_domains'])}.")
    elif field_type in NUMERIC:
        number = Decimal(str(value))
        if "min_value" in v and number < Decimal(str(v["min_value"])):
            raise FieldError(f"Must be at least {v['min_value']}.")
        if "max_value" in v and number > Decimal(str(v["max_value"])):
            raise FieldError(f"Must be at most {v['max_value']}.")
        if "decimal_places" in v and max(0, -number.as_tuple().exponent) > v["decimal_places"]:
            raise FieldError(f"Use at most {v['decimal_places']} decimal places.")
    elif field_type in ("date", "datetime"):
        day = _to_date(value)
        today = timezone.localdate()
        if "min_date" in v and day < date.fromisoformat(v["min_date"]):
            raise FieldError(f"Must be on or after {v['min_date']}.")
        if "max_date" in v and day > date.fromisoformat(v["max_date"]):
            raise FieldError(f"Must be on or before {v['max_date']}.")
        if v.get("no_past") and day < today:
            raise FieldError("Can't be in the past.")
        if v.get("no_future") and day > today:
            raise FieldError("Can't be in the future.")
    elif field_type == "boolean":
        if v.get("must_be_true") and value is not True:
            raise FieldError("This must be checked.")
    elif field_type == "file":
        if "max_files" in v and len(value) > v["max_files"]:
            raise FieldError(f"Attach at most {v['max_files']} files.")
    elif field_type == "multiselect":
        if "min_choices" in v and len(value) < v["min_choices"]:
            raise FieldError(f"Pick at least {v['min_choices']}.")
        if "max_choices" in v and len(value) > v["max_choices"]:
            raise FieldError(f"Pick at most {v['max_choices']}.")
    return value
