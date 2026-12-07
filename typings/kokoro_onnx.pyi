from typing import Any

class Kokoro:
    def __init__(self, model_path: str, voices_path: str) -> None: ...
    def create(
        self,
        text: str,
        voice: str = ...,
        speed: float = ...,
        lang: str = ...,
    ) -> tuple[Any, int]: ...
