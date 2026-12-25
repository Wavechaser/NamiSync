"""Separate asynchronous volume waits from command diagnostics on a shared volume."""

_WAIT = "Waiting for another NamiSync process to release the volume. Press Ctrl+C to cancel.\n"


def diagnostics(stderr: str) -> str:
    return "".join(line for line in stderr.splitlines(keepends=True) if line != _WAIT)
