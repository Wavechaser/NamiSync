"""Dependency-free whole-request admission for command-line adapters."""

MAX_COMMAND_ENVELOPE_BYTES = 65_536
INVALID_COMMAND_REQUEST = "Invalid command request."


def arguments_within_ingress_bound(arguments: list[str]) -> bool:
    return ingress_bytes(arguments) is not None


def ingress_bytes(arguments: list[str]) -> int | None:
    """The vector's UTF-8 bytes with one separator between arguments, or None
    for a vector the bound refuses.

    A command that reads part of its request from files charges those files
    against what is left, so the whole request stays within the bound.
    """

    total = 0
    for index, argument in enumerate(arguments):
        if type(argument) is not str:
            return None
        try:
            encoded_size = len(argument.encode("utf-8"))
        except UnicodeEncodeError:
            return None
        total += encoded_size + (index > 0)
        if total > MAX_COMMAND_ENVELOPE_BYTES:
            return None
    return total
