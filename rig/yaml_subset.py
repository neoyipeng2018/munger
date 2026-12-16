"""A small, strict reader (and writer) for the YAML subset the rig uses.

The spec forbids PyYAML, so case files, answer keys and PREREG parameter
blocks are read with this module instead.

Supported:

* block mappings (``key: value``), nested by indentation (spaces only);
* lists of scalars and lists of mappings (``- item``, ``- key: value``),
  indented under their key or at the key's own indentation;
* plain, single-quoted ('it''s') and double-quoted ("a \\"b\\"") scalars,
  each on one line;
* ``#`` comments, on their own line or after a value (a ``#`` only starts a
  comment at the start of a line or after whitespace, outside quotes).

Plain scalars are typed like YAML 1.2's core schema, narrowed: ``null``/``~``
-> None, ``true``/``false`` -> bool, decimal integers -> int, decimals with a
point -> float. Everything else (dates such as ``2011-06-30``, ``yes``,
``no``) stays a string. Quoted scalars are always strings, and keys are always
strings.

Anything else (flow collections, anchors, aliases, tags, block scalars,
multi-line scalars, document markers, directives, complex keys, nested lists,
tabs in indentation, duplicate keys, ambiguous plain scalars such as
``a: b: c`` or ``007``) raises :class:`YamlSubsetError` naming the line.
"""

import math
import re

__all__ = ["YamlSubsetError", "loads", "load", "dumps"]


class YamlSubsetError(ValueError):
    """Input outside the supported subset. ``line`` is 1-based."""

    def __init__(self, message, line=None, source=None):
        self.message = message
        self.line = line
        self.source = source
        where = source or "<yaml>"
        if line is not None:
            where = "%s: line %d" % (where, line)
        super().__init__("%s: %s" % (where, message))


class _Line:
    __slots__ = ("no", "indent", "text")

    def __init__(self, no, indent, text):
        self.no = no
        self.indent = indent
        self.text = text


_INT = re.compile(r"[-+]?[0-9]+\Z")
_FLOAT = re.compile(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?\Z")
_SPECIAL_FLOAT = re.compile(r"[-+]?\.(inf|nan)\Z", re.IGNORECASE)
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_PLAIN_COMMENT = re.compile(r"[ \t]#")
_NULLS = {"null", "Null", "NULL", "~"}
_TRUES = {"true", "True", "TRUE"}
_FALSES = {"false", "False", "FALSE"}
_ESCAPES = {
    "\\": "\\", '"': '"', "/": "/", "n": "\n", "t": "\t",
    "r": "\r", "0": "\0", "b": "\b", "f": "\f", " ": " ",
}


def _is_item(text):
    return text == "-" or text.startswith("- ")


class _Parser:
    def __init__(self, text, source):
        self.source = source
        self.lines = []
        if text.startswith("﻿"):
            text = text[1:]
        # Only CR, LF and CRLF break lines (YAML 1.2); str.splitlines would also
        # split on NEL, U+2028, form feed and others, which are scalar content.
        for no, raw in enumerate(_LINE_BREAK.split(text), start=1):
            stripped = raw.lstrip(" \t")
            body = stripped.rstrip(" \t")
            if not body or body.startswith("#"):
                continue
            lead = raw[: len(raw) - len(stripped)]
            if "\t" in lead:
                self.fail(no, "tab in indentation; indent with spaces")
            self.lines.append(_Line(no, len(lead), body))
        self.i = 0

    # -- helpers -----------------------------------------------------------

    def fail(self, line, message):
        no = line.no if isinstance(line, _Line) else line
        raise YamlSubsetError(message, no, self.source)

    def peek(self):
        return self.lines[self.i] if self.i < len(self.lines) else None

    # -- structure ---------------------------------------------------------

    def parse(self):
        first = self.peek()
        if first is None:
            return None
        if _is_item(first.text):
            value = self.parse_list(first.indent)
        else:
            if self.find_entry(first) is None:
                self.check_scalar_start(first, first.text)
                self.fail(first, "a document must be a mapping or a list")
            value = self.parse_map(first.indent)
        rest = self.peek()
        if rest is not None:
            if rest.indent != first.indent:
                self.fail(rest, "bad indentation")
            if _is_item(first.text):
                self.fail(rest, "expected a list item ('- ...')")
            self.fail(rest, "a list item where a mapping key was expected")
        return value

    def parse_map(self, indent):
        result = {}
        while True:
            line = self.peek()
            if line is None or line.indent < indent:
                return result
            if line.indent > indent:
                self.fail(line, "unexpected indentation")
            if _is_item(line.text):
                self.fail(line, "a list item where a mapping key was expected")
            entry = self.find_entry(line)
            if entry is None:
                self.check_scalar_start(line, line.text)
                self.fail(line, "expected 'key: value'")
            key, rest = entry
            if key in result:
                self.fail(line, "duplicate key %r" % key)
            self.i += 1
            nxt = self.peek()
            if rest is None:
                if nxt is not None and nxt.indent > indent:
                    if _is_item(nxt.text):
                        value = self.parse_list(nxt.indent)
                    else:
                        value = self.parse_map(nxt.indent)
                elif nxt is not None and nxt.indent == indent and _is_item(nxt.text):
                    value = self.parse_list(indent)
                else:
                    value = None
            else:
                value = self.scalar(line, rest)
                if nxt is not None and nxt.indent > indent:
                    self.fail(nxt, "unexpected indentation (the key above already has a value)")
            result[key] = value

    def parse_list(self, indent):
        items = []
        while True:
            line = self.peek()
            if line is None or line.indent < indent:
                return items
            if line.indent > indent:
                self.fail(line, "unexpected indentation")
            if not _is_item(line.text):
                return items
            after_dash = line.text[1:]
            rest = after_dash.lstrip(" ")
            if not rest or rest.startswith("#"):
                self.i += 1
                nxt = self.peek()
                if nxt is not None and nxt.indent > indent:
                    if _is_item(nxt.text):
                        self.fail(nxt, "nested lists are not supported")
                    items.append(self.parse_map(nxt.indent))
                else:
                    items.append(None)
                continue
            if _is_item(rest):
                self.fail(line, "nested lists are not supported")
            sub_indent = indent + 1 + (len(after_dash) - len(rest))
            if self.find_entry(_Line(line.no, sub_indent, rest)) is not None:
                # Re-read the rest of the line as the first key of a mapping
                # whose continuation lines sit at sub_indent.
                self.lines[self.i] = _Line(line.no, sub_indent, rest)
                items.append(self.parse_map(sub_indent))
            else:
                items.append(self.scalar(line, rest))
                self.i += 1
                nxt = self.peek()
                if nxt is not None and nxt.indent > indent:
                    self.fail(nxt, "unexpected indentation (multi-line scalars are not supported)")

    # -- keys and scalars --------------------------------------------------

    def find_entry(self, line):
        """Return (key, rest) if the line is ``key: ...``, else None.

        ``rest`` is None when nothing (or only a comment) follows the colon.
        """
        text = line.text
        if text[0] in "'\"":
            key, end = self.scan_quoted(line, text, 0)
            pos = end
            while pos < len(text) and text[pos] == " ":
                pos += 1
            if pos >= len(text) or text[pos] != ":":
                return None
            colon = pos
        else:
            colon = None
            for idx, ch in enumerate(text):
                if ch == "#" and idx > 0 and text[idx - 1] in " \t":
                    break
                if ch == ":" and (idx + 1 == len(text) or text[idx + 1] == " "):
                    colon = idx
                    break
            if colon is None:
                return None
            key = text[:colon].rstrip()
            if not key:
                self.fail(line, "empty key")
            if key.startswith("? ") or key == "?":
                self.fail(line, "complex keys ('? ') are not supported")
            self.check_scalar_start(line, key)
        rest = text[colon + 1:].lstrip(" ")
        if not rest or rest.startswith("#"):
            return key, None
        return key, rest

    def scan_quoted(self, line, text, start):
        """Scan a quoted scalar starting at text[start]; return (value, end)."""
        quote = text[start]
        out = []
        pos = start + 1
        while pos < len(text):
            ch = text[pos]
            if quote == "'":
                if ch == "'":
                    if pos + 1 < len(text) and text[pos + 1] == "'":
                        out.append("'")
                        pos += 2
                        continue
                    return "".join(out), pos + 1
                out.append(ch)
                pos += 1
            else:
                if ch == '"':
                    return "".join(out), pos + 1
                if ch == "\\":
                    if pos + 1 >= len(text):
                        break
                    esc = text[pos + 1]
                    if esc in _ESCAPES:
                        out.append(_ESCAPES[esc])
                        pos += 2
                        continue
                    width = {"x": 2, "u": 4, "U": 8}.get(esc)
                    digits = text[pos + 2: pos + 2 + width] if width else ""
                    if width and len(digits) == width and re.fullmatch(r"[0-9a-fA-F]+", digits):
                        out.append(chr(int(digits, 16)))
                        pos += 2 + width
                        continue
                    self.fail(line, "unsupported escape '\\%s' in double-quoted scalar" % esc)
                out.append(ch)
                pos += 1
        self.fail(line, "unterminated quoted scalar (multi-line scalars are not supported)")

    def check_scalar_start(self, line, text):
        first = text[0]
        if text == "---" or text.startswith("--- ") or text == "...":
            self.fail(line, "document markers ('---', '...') are not supported")
        if first == "%":
            self.fail(line, "directives ('%...') are not supported")
        if first in "[{]}":
            self.fail(line, "flow collections ('[...]', '{...}') are not supported")
        if first == "&":
            self.fail(line, "anchors ('&') are not supported")
        if first == "*":
            self.fail(line, "aliases ('*') are not supported")
        if first == "!":
            self.fail(line, "tags ('!') are not supported")
        if first in "|>":
            self.fail(line, "block scalars ('|', '>') are not supported")
        if text == "?" or text.startswith("? "):
            self.fail(line, "complex keys ('? ') are not supported")
        if first in "@`,":
            self.fail(line, "a plain scalar cannot start with the reserved indicator %r; quote it" % first)

    def scalar(self, line, text):
        if text[0] in "'\"":
            value, end = self.scan_quoted(line, text, 0)
            tail = text[end:]
            if tail.strip() and not (tail[0] == " " and tail.lstrip(" ").startswith("#")):
                self.fail(line, "unexpected text after quoted scalar")
            return value
        comment = _PLAIN_COMMENT.search(text)
        if comment is not None:
            text = text[:comment.start()]
        text = text.rstrip(" \t")
        self.check_scalar_start(line, text)
        if _is_item(text):
            self.fail(line, "a list cannot be the inline value of a key")
        if ": " in text or text.endswith(":"):
            self.fail(line, "ambiguous plain scalar %r (contains ': ' or ends with ':'); quote it" % text)
        return self.resolve(line, text)

    def resolve(self, line, text):
        if text in _NULLS:
            return None
        if text in _TRUES:
            return True
        if text in _FALSES:
            return False
        if _INT.match(text):
            digits = text.lstrip("+-")
            if len(digits) > 1 and digits[0] == "0":
                self.fail(line, "ambiguous number %r with a leading zero; quote it" % text)
            return int(text)
        if _FLOAT.match(text):
            return float(text)
        if _SPECIAL_FLOAT.match(text):
            self.fail(line, "special floats (.inf, .nan) are not supported; quote %r" % text)
        return text


def loads(text, source=None):
    """Parse ``text``; return a dict, a list, or None for an empty document."""
    return _Parser(text, source).parse()


def load(path):
    """Read and parse the file at ``path`` (UTF-8). Errors name the file."""
    with open(path, encoding="utf-8") as fh:
        return loads(fh.read(), source=str(path))


# -- writing -----------------------------------------------------------------

_SAFE_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_./-]*\Z")


def _quote(s):
    if _SAFE_PLAIN.match(s) and s not in _NULLS | _TRUES | _FALSES and not _SPECIAL_FLOAT.match(s):
        return s
    out = ['"']
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\x%02x" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _scalar_text(value):
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("cannot write non-finite float %r" % value)
        text = repr(value)
        if not _FLOAT.match(text):
            raise ValueError("cannot write float %r in the subset" % value)
        return text
    if isinstance(value, str):
        return _quote(value)
    raise ValueError("cannot write %r (type %s)" % (value, type(value).__name__))


def _key_text(key):
    if not isinstance(key, str):
        raise ValueError("mapping keys must be strings, got %r" % (key,))
    return _quote(key)


def _dump_map(mapping, indent, out):
    if not mapping:
        raise ValueError("empty mappings cannot be written in the subset")
    pad = " " * indent
    for key, value in mapping.items():
        k = _key_text(key)
        if isinstance(value, dict):
            out.append("%s%s:" % (pad, k))
            _dump_map(value, indent + 2, out)
        elif isinstance(value, (list, tuple)):
            out.append("%s%s:" % (pad, k))
            _dump_list(value, indent + 2, out)
        else:
            out.append("%s%s: %s" % (pad, k, _scalar_text(value)))


def _dump_list(items, indent, out):
    if not items:
        raise ValueError("empty lists cannot be written in the subset")
    pad = " " * indent
    for item in items:
        if isinstance(item, dict):
            sub = []
            _dump_map(item, indent + 2, sub)
            sub[0] = pad + "- " + sub[0][indent + 2:]
            out.extend(sub)
        elif isinstance(item, (list, tuple)):
            raise ValueError("nested lists cannot be written in the subset")
        else:
            out.append("%s- %s" % (pad, _scalar_text(item)))


def dumps(value):
    """Write a dict or list in the subset, such that ``loads(dumps(v)) == v``."""
    out = []
    if isinstance(value, dict):
        _dump_map(value, 0, out)
    elif isinstance(value, (list, tuple)):
        _dump_list(value, 0, out)
    else:
        raise ValueError("the top level must be a dict or a list")
    return "\n".join(out) + "\n"
