from __future__ import annotations

import pytest

from namisync.core.execution import (
    COMMIT_TOKEN_VERSION,
    CommitToken,
    CommitTokenError,
    parse_commit_token,
)
from namisync.core.planning import PlanFingerprint
from namisync.core.scalars import MAX_SAFE_INTEGER


FINGERPRINT = PlanFingerprint("ab" * 32)
DIGEST = bytes(range(32))
LEDGER = "0123456789abcdef" * 2


@pytest.mark.parametrize("ledger", (LEDGER, None))
@pytest.mark.parametrize("count", (0, 1, 1_310, MAX_SAFE_INTEGER))
def test_commit_token_round_trips_its_commitment_fields(
    ledger: str | None, count: int
) -> None:
    token = CommitToken(FINGERPRINT, DIGEST, ledger, count)

    text = token.encode()

    assert text == ".".join(
        (COMMIT_TOKEN_VERSION, FINGERPRINT, DIGEST.hex(), ledger or "-", str(count))
    )
    assert text.isascii()
    assert parse_commit_token(text) == token


def _valid(**fields: str) -> str:
    parts = {
        "version": COMMIT_TOKEN_VERSION,
        "fingerprint": FINGERPRINT,
        "digest": DIGEST.hex(),
        "ledger": LEDGER,
        "count": "7",
    }
    parts.update(fields)
    return ".".join(parts.values())


MALFORMED = (
    "",
    "ns1",
    COMMIT_TOKEN_VERSION + "." + FINGERPRINT,
    _valid(fingerprint=FINGERPRINT.upper()),
    _valid(fingerprint=FINGERPRINT[:-1]),
    _valid(fingerprint=FINGERPRINT + "a"),
    _valid(digest=DIGEST.hex()[:-2]),
    _valid(digest="zz" + DIGEST.hex()[2:]),
    _valid(ledger=LEDGER.upper()),
    _valid(ledger=LEDGER[:-1]),
    _valid(ledger=""),
    _valid(ledger="--"),
    _valid(count=""),
    _valid(count="07"),
    _valid(count="-1"),
    _valid(count="+1"),
    _valid(count="1.0"),
    _valid(count="\u0661"),
    _valid(count=str(MAX_SAFE_INTEGER + 1)),
    _valid(count="1" * 17),
    _valid() + ".",
    _valid() + "\n",
    " " + _valid(),
    _valid().replace(".", ":"),
    _valid() + "x" * 300,
)


@pytest.mark.parametrize("text", MALFORMED)
def test_parse_refuses_anything_it_did_not_write(text: str) -> None:
    with pytest.raises(CommitTokenError) as raised:
        parse_commit_token(text)

    assert str(raised.value) == "not a commit token NamiSync printed"


@pytest.mark.parametrize(
    "text",
    (
        _valid(version="ns2"),
        _valid(version="ns0"),
        "ns9.whatever-comes-later",
    ),
)
def test_parse_refuses_another_version_by_name(text: str) -> None:
    with pytest.raises(CommitTokenError) as raised:
        parse_commit_token(text)

    assert str(raised.value) == "a commit token from another NamiSync version"


@pytest.mark.parametrize("value", (None, b"ns1", 1, ["ns1"]))
def test_parse_refuses_values_that_are_not_text(value: object) -> None:
    with pytest.raises(CommitTokenError):
        parse_commit_token(value)


def test_parse_errors_never_reflect_the_given_text() -> None:
    secret = "C:\\Users\\someone\\private\u202e.txt"
    for text in (secret, f"{COMMIT_TOKEN_VERSION}.{secret}", f"ns2.{secret}"):
        with pytest.raises(CommitTokenError) as raised:
            parse_commit_token(text)
        assert "private" not in str(raised.value)
        assert raised.value.args == (str(raised.value),)


@pytest.mark.parametrize(
    "fields",
    (
        ("short", DIGEST, LEDGER, 1),
        (FINGERPRINT.upper(), DIGEST, LEDGER, 1),
        (FINGERPRINT, DIGEST[:31], LEDGER, 1),
        (FINGERPRINT, bytearray(DIGEST), LEDGER, 1),
        (FINGERPRINT, DIGEST, LEDGER.upper(), 1),
        (FINGERPRINT, DIGEST, "", 1),
    ),
)
def test_commit_token_rejects_invalid_fields(fields: tuple[object, ...]) -> None:
    with pytest.raises(ValueError):
        CommitToken(*fields)


@pytest.mark.parametrize("count", (-1, MAX_SAFE_INTEGER + 1, True, 1.0))
def test_commit_token_count_is_a_safe_integer(count: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        CommitToken(FINGERPRINT, DIGEST, LEDGER, count)
