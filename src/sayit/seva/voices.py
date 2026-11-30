"""Where the two voices come from.

Meta MMS-TTS conversions, CC-BY-NC 4.0 (non-commercial use only). Pinned to one
revision and checked by hash.
"""

TTS_BASE = (
    "https://huggingface.co/willwade/mms-tts-multilingual-models-onnx/resolve/"
    "4f49fc254f11ddb0e35fbf25b6e48b04463a6779"
)
TTS_SHA256 = {
    "kan": {
        "model.onnx": "9644cfa46c5802c4c2c8196f91eedc0cd54d46527bbc32589ebaf967ed07591f",
        "tokens.txt": "a4a44037f7492c9e5b69a4483250e54af9a2d528bd4e19de95a21ff0c5e82a8a",
    },
    "hin": {
        "model.onnx": "c44b4179e7ff0da4d76eac3929fc1dbd67c51f02da8fca083c445e17450c3f75",
        "tokens.txt": "aa9abf8320da4ca80b153c51e2d3b6b52cb41e930ccc16dec570e70726ab3dd6",
    },
}
