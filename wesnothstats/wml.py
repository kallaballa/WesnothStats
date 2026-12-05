"""A small, tolerant WML (Wesnoth Markup Language) reader.

Replays and savegames are WML documents: a sequence of ``key=value`` attributes
and nested ``[tag] ... [/tag]`` blocks.  Attributes are usually double quoted and
a quoted value may span multiple lines (``map_data``, ``objectives``) and may
itself contain ``[``/``]`` (Lua source, formatted text), so the scanner is
quote-aware rather than line based.

The reader is deliberately forgiving: anything it cannot make sense of is skipped
instead of raising, because a single malformed game must not abort a bulk run.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

_WS = " \t\r\n"
_WS_SET = set(_WS)

# A tag opening: ``[`` + optional whitespace + name (letters/digits/_/|/.) +
# whitespace + ``]``.  Used to tell a real WML tag from a stray ``[`` inside a
# quoted objectives string.
_TAG_OPEN = re.compile(r"\[\s*([A-Za-z0-9_|./-]+)\s*\]")


class Config:
    """A WML node: an ordered list of attributes plus ordered child tags."""

    __slots__ = ("attrs", "children")

    def __init__(self) -> None:
        self.attrs: dict[str, str] = {}
        self.children: list[tuple[str, Config]] = []

    # -- lookups -----------------------------------------------------------
    def get(self, key: str, default: str | None = None) -> str | None:
        return self.attrs.get(key, default)

    def get_int(self, key: str, default: int = 0) -> int:
        raw = self.attrs.get(key)
        if raw is None or raw == "":
            return default
        try:
            return int(raw)
        except ValueError:
            try:
                return int(float(raw))
            except ValueError:
                return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        raw = self.attrs.get(key)
        if raw is None or raw.strip() == "":
            return default
        return raw.strip().lower() in ("yes", "true", "1")

    def child(self, name: str) -> Config | None:
        for tag, node in self.children:
            if tag == name:
                return node
        return None

    def children_named(self, name: str) -> list[Config]:
        return [node for tag, node in self.children if tag == name]

    def iter_named(self, name: str) -> Iterator[Config]:
        for tag, node in self.children:
            if tag == name:
                yield node

    def has(self, name: str) -> bool:
        return self.child(name) is not None

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Config(attrs={self.attrs!r}, tags={[t for t, _ in self.children]})"


def parse(text: str) -> Config:
    """Parse a WML document into a :class:`Config` tree."""
    root = Config()
    stack: list[Config] = [root]
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in _WS_SET:
            i += 1
            continue
        if c == "#":
            nl = text.find("\n", i)
            i = n if nl < 0 else nl + 1
            continue
        if c == "[":
            # WML tags are ``[name]`` or ``[/name]``.  A ``[`` may also appear
            # inside a mission ``objectives`` string (a translated string can
            # embed formatting); require a plausible tag name so such a ``[``
            # is treated as text, not an empty tag.  Whitespace between ``[``
            # and the name is allowed (``[ scenario ]``).
            m = _TAG_OPEN.match(text, i)
            if m is None:
                i += 1
                continue
            name = m.group(1).strip()
            if name.startswith("/"):
                if len(stack) > 1:
                    stack.pop()
            elif name:
                node = Config()
                stack[-1].children.append((name, node))
                stack.append(node)
            i = m.end()
            continue

        # attribute: name = value
        j = i
        while j < n and text[j] not in "= \t\r\n[]":
            j += 1
        name = text[i:j]
        k = j
        while k < n and text[k] in _WS_SET:
            k += 1
        if name and k < n and text[k] == "=":
            k += 1
            while k < n and text[k] in _WS_SET:
                k += 1
            value, k = _read_value(text, k)
            stack[-1].attrs[name] = value
            i = k
        else:
            # Not a recognised token; skip one character to guarantee progress.
            i = i + 1 if j == i else j
    return root


def _read_value(text: str, i: int) -> tuple[str, int]:
    n = len(text)
    if i < n and text[i] == '"':
        i += 1
        buf: list[str] = []
        while i < n:
            ch = text[i]
            if ch == '"':
                # WML doubles a quote to embed one:  key="a""b"  ->  a"b
                if i + 1 < n and text[i + 1] == '"':
                    buf.append('"')
                    i += 2
                    continue
                i += 1
                break
            buf.append(ch)
            i += 1
        return "".join(buf), i
    # bareword value: ends at whitespace or the start of a tag
    start = i
    while i < n and text[i] not in _WS_SET and text[i] != "[":
        i += 1
    return text[start:i], i
