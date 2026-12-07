import wave
from typing import Any

class SynthesisConfig:
    def __init__(
        self,
        volume: float = ...,
        length_scale: float = ...,
        noise_scale: float = ...,
        noise_w_scale: float = ...,
    ) -> None: ...

class PiperVoice:
    @staticmethod
    def load(model_path: str, config_path: str | None = ...) -> PiperVoice: ...
    def synthesize_wav(
        self, text: str, wav_writer: wave.Wave_write, syn_config: SynthesisConfig | None = ...
    ) -> None: ...
    def synthesize(self, text: str, syn_config: SynthesisConfig | None = ...) -> Any: ...
