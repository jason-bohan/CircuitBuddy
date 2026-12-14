# CircuitBuddy Display for Android

This native **offline Replay** prototype reads the same four captured FM-1 SysEx
streams as the iPhone display. Pick **Sample editor**, **Phrase**, **Song** or
**Kit**. **Song** pins the song overview for that recording; **Live** follows its
recorded page. A recording is a snapshot, not live hardware or an animation.
The app does not use Bluetooth, networking, an account or firmware writes.

It links the existing C `LogicalState` decoder and `LogicalScene` renderer through
JNI. Android Canvas draws the scene using the shared Barlow font and the
original 844 × 390 design, scaled to the available screen. Brief C-to-Java
callbacks run on the UI thread during a draw. Replaying another stream resets
the decoder; song overview is only as complete as that stream's rack data.

## Build

Open `android/` in Android Studio with JDK 17 and Gradle 8.13, or use the
official Gradle 8.13 distribution on the command line. Install Android SDK
Platform 36, NDK 27.3.13750724 and Android CMake 3.31.5 through SDK Manager:

```sh
sdkmanager 'platforms;android-36' 'build-tools;36.0.0' 'ndk;27.3.13750724' 'cmake;3.31.5'
gradle -p android --no-daemon :app:assembleDebug
```

The debug APK is `android/app/build/outputs/apk/debug/app-debug.apk`.
It targets API 36, runs on Android 12+, and includes arm64-v8a and x86_64.
The **Android display replay** GitHub Actions job runs the shared JNI smoke,
builds the APK, verifies the packaged native libraries and exact fixtures,
and publishes a temporary debug artifact. Debug APK only, not a store release.

## Verification

On Linux with a full JDK and a C compiler:

```sh
bash android/tests/replay-smoke.sh
```

This runs the real JNI library and checks callbacks, switching to Song, and
resetting between all four streams. It does not measure Android drawing or
test USB/Bluetooth. On an Android device/emulator, open the APK, switch
through all four recordings and Song/Live, rotate the screen, and confirm
the scene and controls stay legible and inside the available display.
Physical device verification remains owner bench.

## Later: live output

Add explicit opt-in BLE MIDI pairing as a separate slice. Use
[Android MidiManager](https://developer.android.com/reference/android/media/midi/MidiManager)
and request
[Nearby Devices permissions](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions)
only for that flow. Reuse the existing logical request/HELLO contract, isolate
late packets on reconnect, and add the existing pixel fallback only when
tested. Confirm background, reconnect, and input-to-draw latency with an
owner's real FM-1; Replay alone does not verify any of those behaviors.
