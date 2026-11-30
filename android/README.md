# SayIt Seva for Android

The same Seva session, rules and screens as the desktop app, running on the
phone. Speech is done on the phone by sherpa-onnx. **Demo only: nothing is sent
to any government portal.**

Status: tested on an Android 14 emulator (model download, recognition, spoken
lines, demo flow, microphone capture, receipt saving). **Not yet tried on a real
phone**, and the emulator's microphone only hears silence, so recording a real
voice on Android is untested.

## Install on a phone

Needs Android 10 or newer on a 64-bit (arm64) phone, about 1 GB free and Wi-Fi
for the first run.

1. Copy `SayItSeva-android.apk` to the phone and open it. Allow "install unknown
   apps" when asked. It is a debug-signed test build.
2. Open SayIt Seva, allow the microphone, tap **Download now** (about 600 MB,
   once).
3. Tap **Start demo**.
4. **Show citizen screen** flips the phone to her view; hold the button at the
   bottom while she speaks.

With a USB cable and USB debugging turned on: `adb install -r SayItSeva-android.apk`.

## Differences from the desktop app

- Kannada and Hindi only: the large English model is not used.
- One screen that flips between operator and citizen.
- The audio receipt is a WAV file, saved to Downloads.
- The local server asks for a key only this app has, because other apps on a
  phone can reach `127.0.0.1`.

## Build

Needs JDK 17, Python 3.12, Gradle 8.13, the Android SDK (platform 35, build tools
35.0.0) and `sherpa-onnx-1.13.8.aar` from the sherpa-onnx releases page, saved in
`app/libs/`. Put `sdk.dir=<SDK folder>` (forward slashes) in `local.properties`.

```powershell
gradle :app:assembleDebug
```

Optional properties: `-PsherpaAar=<file>`, `-PsevaBuildDir=<folder>`,
`-PbuildPython=<python.exe>`, and `-PsevaAbi=x86_64` for an emulator.

The voices are Meta MMS-TTS, CC-BY-NC 4.0: non-commercial use only.
