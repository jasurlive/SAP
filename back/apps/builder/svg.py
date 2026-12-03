"""Custom SVG icons: keep only drawing, drop everything that can run or fetch something.

An uploaded SVG is parsed and rebuilt from an allow-list of elements and attributes:
no <script>, <foreignObject>, event handlers (onload=...), external links (href only to "#id" inside the
file), no DOCTYPE / entities, no url(...) to anything but "#id". The browser also shows icons as CSS masks
or <img> sources, where scripts never run, so this is two layers of protection.
"""

import re
import xml.etree.ElementTree as ET

MAX_BYTES = 100_000
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ELEMENTS = {
    "svg", "g", "path", "circle", "ellipse", "line", "polyline", "polygon", "rect", "defs", "lineargradient",
    "radialgradient", "stop", "clippath", "mask", "symbol", "use", "title", "desc",
}
ATTRIBUTES = {
    "viewbox", "width", "height", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "d", "points",
    "fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "opacity", "transform",
    "id", "class", "clip-path", "clip-rule", "mask", "offset", "stop-color", "stop-opacity", "gradientunits",
    "gradienttransform", "spreadmethod", "fx", "fy", "preserveaspectratio", "href", "style", "vector-effect",
    "shape-rendering", "xmlns",
}
SAFE_URL_RE = re.compile(r"url\(\s*['\"]?#[\w\-:.]+['\"]?\s*\)", re.I)
STYLE_BAD_RE = re.compile(r"(expression|javascript:|@import|url\()", re.I)


class SvgError(ValueError):
    pass


def _local(name):
    return name.rsplit("}", 1)[-1].lower()


def _clean_value(name, value):
    value = value.strip()
    if name == "href":
        return value if value.startswith("#") else None
    if "url(" in value.lower():
        # only references to things inside this file: fill="url(#grad)"
        return value if not SAFE_URL_RE.sub("", value).lower().count("url(") else None
    if name == "style" and STYLE_BAD_RE.search(value):
        return None
    if "javascript:" in value.lower() or "data:" in value.lower():
        return None
    return value


def _copy(source, parent=None):
    tag = _local(source.tag)
    if tag not in ELEMENTS:
        return None
    attrs = {}
    for raw_name, value in source.attrib.items():
        name = _local(raw_name)
        if name.startswith("on") or name not in ATTRIBUTES or name == "xmlns":
            continue
        clean = _clean_value(name, value)
        if clean is not None:
            attrs["viewBox" if name == "viewbox" else name] = clean
    element = ET.Element(tag if tag in ("svg",) else _case(tag), attrs) if parent is None else ET.SubElement(parent, _case(tag), attrs)
    if tag in ("title", "desc"):
        element.text = (source.text or "")[:200]
    for child in source:
        _copy(child, element)
    return element


def _case(tag):
    return {"lineargradient": "linearGradient", "radialgradient": "radialGradient", "clippath": "clipPath"}.get(tag, tag)


def sanitize(text):
    """Return a clean SVG document (str) or raise SvgError with a message for the person uploading."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise SvgError("The file isn't UTF-8 text.") from exc
    if len(text.encode()) > MAX_BYTES:
        raise SvgError(f"The SVG is larger than {MAX_BYTES // 1000} KB. Simplify it first.")
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise SvgError("SVGs with DOCTYPE or ENTITY declarations aren't accepted.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise SvgError(f"Not a valid SVG file: {exc}.") from exc
    if _local(root.tag) != "svg":
        raise SvgError("The file's root element must be <svg>.")
    clean = _copy(root)
    if "viewBox" not in clean.attrib:
        try:
            w = float(re.sub(r"[a-z%]+$", "", clean.get("width", "")))
            h = float(re.sub(r"[a-z%]+$", "", clean.get("height", "")))
        except ValueError as exc:
            raise SvgError("The SVG needs a viewBox (or width and height).") from exc
        clean.set("viewBox", f"0 0 {w:g} {h:g}")
    clean.attrib.pop("width", None)  # the icon takes the size of where it is shown
    clean.attrib.pop("height", None)
    clean.set("xmlns", SVG_NS)
    if not len(clean):
        raise SvgError("The SVG has nothing to draw.")
    return ET.tostring(clean, encoding="unicode")
