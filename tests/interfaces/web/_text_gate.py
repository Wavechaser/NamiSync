"""Static layer of the M2-A13b text-comparison gate.

M2-A13b closes on "no code compares message texts": holders store frozen
causes and only wording() turns a cause into text. This scanner finds the
places shipped desktop assets decide something by comparing text:

- ``compare``: ``===``, ``!==``, ``==`` or ``!=`` with a text operand, unless
  the other operand is exactly ``null`` or ``undefined`` (presence, not text).
- ``membership``: ``has``, ``includes``, ``indexOf``, ``lastIndexOf``,
  ``startsWith``, ``endsWith``, ``test``, ``match`` or ``search`` with text in
  the receiver or the arguments.
- ``switch``: ``switch`` on text, or a ``case`` labelled with text.
- ``set``: ``new Set`` or ``new Map`` built with text other than literals;
  a literal element alone (a display label) does not count. Display-only
  dedupe of rendered text belongs in one render.js helper (joinDistinctText),
  like render memoization (updateText).
- ``causes-literal``: a causes.js prose literal repeated in another asset.

Text is a prose literal (a letter, and whitespace or sentence punctuation at
its end; templates count), a wording constant, a single-word literal bound to
a wording constant anywhere (``"Ready"`` once ``IDLE = "Ready"`` binds it) or
named as the whole ``text:`` of a causes.js entry (``{ text: "Ready" }``), a
``wording(`` call, a ``textContent``/``innerText`` read outside render.js
(render memoization belongs in one render.js helper), or a file-local
``const``/``let``/``var`` whose whole initializer is one chain that starts
with text, reads DOM text, or is a ``new Set``/``new Map`` holding text
(``const expected = ERROR_MESSAGES[code]``). A wording constant is an
UPPER_CASE binding of a prose literal, of a lone Title-case word, of a
collection of prose and other wording constants, or of an initializer that
calls ``wording(``, in any asset. Split
(``"a" + "b"``) and escaped literals are folded before matching. Each operator,
call or constructor is reported once.

Not this layer's job: holder presence, copies between holders, and text stored
under a code-looking name. Those belong to the probe-time invariant (step 7)
over the holder list in the M2-A13b row.

Remaining evasions (not detected): a single-word literal no wording constant
binds (``x === "Done"``); text returned by a function and compared at the call
(``executionRefusalMessage(r) === x``; once stored it falls to the runtime
invariant); text reached through a holder, parameter, container, reassigned
``let``, import alias or computed key; a comparison hidden in a helper
(``same(a, b)``, ``Object.is``, ``JSON.stringify``, ``Array.prototype.some``)
or done with ``<``/``>``; and a ``Map`` lookup keyed by such text.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping

RULES = frozenset({"compare", "membership", "switch", "set", "causes-literal"})
DOM_TEXT = frozenset({"textContent", "innerText"})
MEMBERSHIP = frozenset({"has", "includes", "indexOf", "lastIndexOf", "startsWith", "endsWith",
                        "test", "match", "search"})
COMPARE = frozenset({"===", "!==", "==", "!="})
KEYWORDS = frozenset({"if", "while", "for", "switch", "return", "typeof", "case", "new", "await", "void", "in",
                      "of", "instanceof", "delete", "throw", "else", "do", "yield", "catch"})
_COLLECTION = frozenset({"Object", "freeze", "new", "Set", "Map"})
_TOKEN = re.compile(
    r"(?P<space>\s+)|(?P<comment>//[^\n]*|/\*.*?\*/)"
    r"|(?P<ident>[A-Za-z_$][\w$]*)|(?P<num>\d[\w.]*)"
    r"|(?P<punct>\?\?=|\?\.(?!\d)|\.\.\.|===|!==|>>>=|<<=|>>=|\*\*=|&&=|\|\|=|=>|==|!=|<=|>=|&&|\|\|"
    r"|\?\?|\+\+|--|\*\*|[-+*/%&|^]=|<<|>>>|>>|[{}()\[\];,<>+\-*/%&|^!~?:=.@#])",
    re.S,
)
_REGEX_PREFIX = frozenset({"(", ",", "=", ":", "[", "!", "&", "|", "?", "{", "}", ";", "&&", "||", "??",
                           "return", "typeof", "case", "=>", "===", "!==", "==", "!="})


class Token:
    __slots__ = ("kind", "text")

    def __init__(self, kind: str, text: str) -> None:
        self.kind, self.text = kind, text


def _quoted_end(source: str, start: int, substitutions: list[str] | None = None) -> int:
    quote, index = source[start], start + 1
    while index < len(source):
        char = source[index]
        if char == "\\":
            index += 2
            continue
        if quote == "`" and source.startswith("${", index):
            end = _substitution_end(source, index + 2)
            if substitutions is not None:
                substitutions.append(source[index + 2:end])
            index = end + 1
            continue
        if char == quote:
            return index + 1
        index += 1
    raise ValueError(f"unterminated string at {start}")


def _substitution_end(source: str, index: int) -> int:
    depth = 0
    while index < len(source):
        char = source[index]
        if char in "\"'`":
            index = _quoted_end(source, index)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                return index
            depth -= 1
        index += 1
    raise ValueError("unterminated template substitution")


def _regex_end(source: str, start: int) -> int:
    index, in_class = start + 1, False
    while index < len(source):
        char = source[index]
        if char == "\\":
            index += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            index += 1
            while index < len(source) and source[index].isalpha():
                index += 1
            return index
        index += 1
    raise ValueError(f"unterminated regex at {start}")


def _decode(text: str) -> str:
    text = re.sub(r"\\u\{([0-9a-fA-F]+)\}", lambda match: chr(int(match[1], 16)), text)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda match: chr(int(match[1], 16)), text)
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda match: chr(int(match[1], 16)), text)


def tokenize(source: str) -> list[Token]:
    """Tokens of source; template substitutions follow as separate statements."""
    tokens: list[Token] = []
    substitutions: list[str] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char in "\"'`":
            end = _quoted_end(source, index, substitutions)
            tokens.append(Token("str", _decode(source[index:end])))
        elif char == "/" and not source.startswith(("//", "/*"), index) and (
                not tokens or tokens[-1].text in _REGEX_PREFIX):
            end = _regex_end(source, index)
            tokens.append(Token("regex", source[index:end]))
        else:
            match = _TOKEN.match(source, index)
            if match is None:
                raise ValueError(f"cannot tokenize {source[index:index + 20]!r}")
            end = match.end()
            if match.lastgroup not in ("space", "comment"):
                tokens.append(Token(match.lastgroup, match.group()))
        index = end
    out: list[Token] = []
    for token in tokens:  # fold "a" + "b", so splitting a string evades nothing
        if (token.kind == "str" and len(out) >= 2 and out[-1].text == "+" and out[-2].kind == "str"
                and "`" not in (out[-2].text[0], token.text[0])):
            out.pop()
            previous = out.pop()
            token = Token("str", previous.text[0] + previous.text[1:-1] + token.text[1:-1] + previous.text[0])
        out.append(token)
    for substitution in substitutions:
        out += [Token("punct", ";"), *tokenize(substitution), Token("punct", ";")]
    return out


def _pairs(tokens: list[Token]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for index, token in enumerate(tokens):
        if token.kind == "punct" and token.text in ("(", "[", "{"):
            stack.append(index)
        elif token.kind == "punct" and token.text in (")", "]", "}"):
            opener = stack.pop()
            pairs[opener], pairs[index] = index, opener
    return pairs


def is_prose(token: Token) -> bool:
    """A string literal that reads as user-facing wording."""
    value = token.text[1:-1]
    return token.kind == "str" and bool(re.search(r"[A-Za-z]", value)) and bool(re.search(r"\s|[.…!?]$", value))


def _chain_back(tokens: list[Token], end: int, pairs: dict[int, int]) -> int:
    """Start of the postfix expression that ends at token index end."""
    index = end
    while index >= 0:
        token = tokens[index]
        if token.kind == "punct" and token.text in (")", "]"):
            before = pairs[index] - 1
            if before >= 0 and tokens[before].text == "?.":
                before -= 1
            if before >= 0 and ((tokens[before].kind == "ident" and tokens[before].text not in KEYWORDS)
                                or tokens[before].text in (")", "]")):
                index = before
                continue
            index = pairs[index]
        elif token.kind not in ("ident", "str", "num", "regex") or token.text in KEYWORDS:
            return index + 1
        if index >= 2 and tokens[index - 1].text in (".", "?."):
            index -= 2
            continue
        return index - 1 if index >= 1 and tokens[index - 1].text == "new" else index
    return 0


def _chain_forward(tokens: list[Token], start: int, pairs: dict[int, int]) -> int:
    """End (exclusive) of the postfix expression that starts at token index start."""
    index = start
    while index < len(tokens) and tokens[index].text in ("!", "typeof", "new", "await", "void"):
        index += 1
    if index < len(tokens) and tokens[index].text in ("(", "["):
        index = pairs[index] + 1
    elif index < len(tokens) and tokens[index].kind in ("ident", "str", "num", "regex") \
            and tokens[index].text not in KEYWORDS:
        index += 1
    else:
        return start
    while index < len(tokens):
        if tokens[index].text in (".", "?.") and index + 1 < len(tokens) and tokens[index + 1].kind == "ident":
            index += 2
        elif tokens[index].text in ("(", "[") or (tokens[index].text == "?." and index + 1 < len(tokens)):
            index = pairs[index + (tokens[index].text == "?.")] + 1
        else:
            return index
    return index


def _expression_end(tokens: list[Token], start: int) -> int:
    """End (exclusive) of the expression starting at start: the next ; or , at depth 0."""
    depth, index = 0, start
    while index < len(tokens):
        text = tokens[index].text
        if tokens[index].kind == "punct" and text in ("(", "[", "{"):
            depth += 1
        elif tokens[index].kind == "punct" and text in (")", "]", "}"):
            if depth == 0:
                return index
            depth -= 1
        elif depth == 0 and text in (";", ","):
            return index
        index += 1
    return index


def _snippet(tokens: list[Token], start: int, end: int) -> str:
    """Stable anchor text for tokens[start:end]: normalized spacing, no line numbers."""
    parts: list[str] = []
    for token in tokens[start:end]:
        glued = parts and (parts[-1] in (".", "?.", "(", "[", "!")
                           or (token.kind == "punct" and token.text in (".", "?.", "(", "[", ")", "]", ",", ";")))
        if parts and not glued:
            parts.append(" ")
        parts.append(token.text)
    text = "".join(parts)
    return text if len(text) <= 160 else text[:157] + "..."


def _wording(scripts: Mapping[str, list[Token]]) -> tuple[frozenset[str], frozenset[str]]:
    """Wording constant names, and the single-word literals bound to them."""
    names: set[str] = set()
    causes = scripts.get("causes.js", [])
    words: set[str] = {  # a causes.js entry's single-word text is wording too: { text: "Ready" }
        causes[index + 2].text[1:-1] for index in range(len(causes) - 2)
        if causes[index].text == "text" and causes[index + 1].text == ":" and causes[index + 2].kind == "str"
        and re.fullmatch(r"[A-Z][a-z]+", causes[index + 2].text[1:-1])}
    changed = True
    while changed:
        changed = False
        for tokens in scripts.values():
            for index in range(len(tokens) - 3):
                target = tokens[index + 1]
                if tokens[index].text not in ("const", "let", "var") or tokens[index + 2].text != "=" \
                        or target.text in names or not re.fullmatch(r"[A-Z][A-Z0-9_]+", target.text):
                    continue
                rhs = tokens[index + 3:_expression_end(tokens, index + 3)]
                if len(rhs) == 1 and rhs[0].kind == "str" and re.fullmatch(r"[A-Z][a-z]+", rhs[0].text[1:-1]):
                    words.add(rhs[0].text[1:-1])
                elif any(item.text == "wording" and position + 1 < len(rhs) and rhs[position + 1].text == "("
                         for position, item in enumerate(rhs)):
                    pass
                elif not (any(is_prose(item) or item.text in names for item in rhs) and all(
                        item.kind == "punct" or is_prose(item) or item.text in names or item.text in _COLLECTION
                        or (position + 1 < len(rhs) and rhs[position + 1].text == ":")
                        for position, item in enumerate(rhs))):
                    continue
                names.add(target.text)
                changed = True
    return frozenset(names), frozenset(words)


class _File:
    def __init__(self, name: str, tokens: list[Token], names: frozenset[str], words: frozenset[str]) -> None:
        self.name, self.tokens, self.pairs = name, tokens, _pairs(tokens)
        self.names, self.words, self.aliases = names, words, set()
        for index in range(len(tokens) - 3):  # in source order, so one alias may name another
            if tokens[index].text in ("const", "let", "var") and tokens[index + 1].kind == "ident" \
                    and tokens[index + 2].text == "=":
                head, end = index + 3, _expression_end(tokens, index + 3)
                head += tokens[head].text == "await"
                collection = tokens[head].text == "new" and tokens[head + 1].text in ("Set", "Map")
                if _chain_forward(tokens, head, self.pairs) == end and (self.text_at(head) or any(
                        (collection or tokens[position].text in DOM_TEXT) and self.text_at(position)
                        for position in range(head, end))):
                    self.aliases.add(tokens[index + 1].text)

    def text_at(self, index: int) -> bool:
        tokens, token = self.tokens, self.tokens[index]
        previous = tokens[index - 1].text if index else ""
        if token.kind == "str":
            if token.text[1:-1] in DOM_TEXT and previous == "[":
                return self.name != "render.js"
            return is_prose(token) or token.text[1:-1] in self.words
        if token.kind != "ident":
            return False
        if previous in (".", "?."):
            return token.text in DOM_TEXT and self.name != "render.js"
        if token.text == "wording":
            return index + 1 < len(tokens) and tokens[index + 1].text == "("
        return token.text in self.names or token.text in self.aliases

    def text_in(self, start: int, end: int) -> bool:
        return any(self.text_at(index) for index in range(start, end))


def scan(name: str, source: str, names: frozenset[str] = frozenset(), words: frozenset[str] = frozenset(),
         causes_literals: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    """(rule, anchor) for each text comparison site in one asset."""
    tokens = tokenize(source)
    facts = _File(name, tokens, names, words)
    pairs = facts.pairs
    found: list[tuple[str, str]] = []
    for index, token in enumerate(tokens):
        text, after = token.text, tokens[index + 1].text if index + 1 < len(tokens) else ""
        if token.kind == "punct" and text in COMPARE:
            left = _chain_back(tokens, index - 1, pairs)
            left -= left > 0 and tokens[left - 1].text == "typeof"
            right = _chain_forward(tokens, index + 1, pairs)
            presence = any(end - start == 1 and tokens[start].text in ("null", "undefined")
                           for start, end in ((left, index), (index + 1, right)))
            if not presence and (facts.text_in(left, index) or facts.text_in(index + 1, right)):
                found.append(("compare", _snippet(tokens, left, right)))
        elif token.kind == "ident" and text in MEMBERSHIP and index >= 2 and tokens[index - 1].text in (".", "?.") \
                and after == "(":
            receiver, close = _chain_back(tokens, index - 2, pairs), pairs[index + 1]
            if facts.text_in(receiver, close):
                found.append(("membership", _snippet(tokens, receiver, close + 1)))
        elif text == "switch" and after == "(" and facts.text_in(index + 2, pairs[index + 1]):
            found.append(("switch", _snippet(tokens, index, pairs[index + 1] + 1)))
        elif text == "case" and token.kind == "ident":
            end = _chain_forward(tokens, index + 1, pairs)
            if facts.text_in(index + 1, end):
                found.append(("switch", _snippet(tokens, index, end)))
        elif text == "new" and after in ("Set", "Map") and index + 2 < len(tokens) and tokens[index + 2].text == "(":
            close = pairs[index + 2]
            if any(tokens[position].kind != "str" and facts.text_at(position) for position in range(index + 3, close)):
                found.append(("set", _snippet(tokens, index, close + 1)))
        if token.kind == "str" and text[1:-1] in causes_literals:
            found.append(("causes-literal", text))
    return found


def scan_assets(assets: Mapping[str, str]) -> Counter[tuple[str, str, str]]:
    """Counter of (file, rule, anchor) over every shipped JavaScript asset."""
    scripts = {name: tokenize(source) for name, source in assets.items() if name.endswith(".js")}
    names, words = _wording(scripts)
    causes = frozenset(token.text[1:-1] for token in scripts.get("causes.js", []) if is_prose(token))
    found: Counter[tuple[str, str, str]] = Counter()
    for name, source in assets.items():
        if name.endswith(".js"):
            literals = frozenset() if name == "causes.js" else causes
            for rule, anchor in scan(name, source, names, words, literals):
                found[(name, rule, anchor)] += 1
    return found
