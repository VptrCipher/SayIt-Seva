"""Download the models Seva needs. Runs only when a person asks for it.

The only part of Seva that uses the network, and it uploads nothing.
"""

from __future__ import annotations

from sayit.core.asr.language_routing import (
    DEFAULT_MODEL_BY_LANGUAGE,
    resolve_model_for_language,
)
from sayit.core.asr.models.downloader import ModelDownloader
from sayit.core.asr.models.registry import ModelFile, ModelInfo

from .tts_adapter import MODEL_FOLDER, models_root
from .voices import TTS_BASE, TTS_SHA256


def voice_installed(folder: str) -> bool:
    return all((models_root() / folder / name).is_file() for name in TTS_SHA256[folder])


def progress():
    shown = [-10]

    def report(done: int, total: int) -> None:
        percent = done * 100 // total
        if percent >= shown[0] + 10:
            shown[0] = percent
            print(f"    {percent}%", flush=True)

    return report


def fetch_recognisers() -> None:
    for lang in DEFAULT_MODEL_BY_LANGUAGE:
        route = resolve_model_for_language(lang)
        if route.installed:
            continue
        print(f"Downloading the '{lang}' recognition model ({route.model_id})")
        ModelDownloader().download(route.model_id, on_progress=progress())


def fetch_voices() -> None:
    for folder in MODEL_FOLDER.values():
        if voice_installed(folder):
            continue
        print(f"Downloading the '{folder}' voice")
        info = ModelInfo(
            id=folder,
            name=folder,
            type="vits",
            files=[
                ModelFile(f"{TTS_BASE}/{folder}/{name}", name, sha)
                for name, sha in TTS_SHA256[folder].items()
            ],
        )
        models_root().mkdir(parents=True, exist_ok=True)
        ModelDownloader()._download_multi_file(
            info, str(models_root()), progress(), None
        )


def checks() -> dict[str, bool]:
    out = {
        f"Speech recognition [{lang}]": resolve_model_for_language(lang).installed
        for lang in DEFAULT_MODEL_BY_LANGUAGE
    }
    for lang, folder in MODEL_FOLDER.items():
        out[f"Voice [{lang}]"] = voice_installed(folder)
    return out


def report() -> bool:
    results = checks()
    print()
    for name, ok in results.items():
        print(f"  {'OK     ' if ok else 'MISSING'}  {name}")
    return all(results.values())


def fetch_all() -> None:
    fetch_recognisers()
    fetch_voices()
