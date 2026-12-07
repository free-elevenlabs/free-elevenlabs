from typing import Any, BinaryIO

def write(
    file: str | BinaryIO,
    data: Any,
    samplerate: int,
    format: str | None = ...,
    subtype: str | None = ...,
) -> None: ...
