# CircuitBuddy Display for Android

This native display app reads live CircuitBuddy firmware over Bluetooth MIDI.
Its **offline Replay** mode reads the same four captured FM-1 SysEx
streams as the iPhone display. Pick **Sample editor**, **Phrase**, **Song** or
**Kit**. **Song** pins the song overview for that recording; **Live** follows its
recorded page. A recording is a snapshot, not live hardware or an animation.
Replay needs no Bluetooth permission. The app uses no internet connection,
account, storage permission, or firmware writes.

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

This runs the real JNI library and checks callbacks and resetting between
all four recordings. It also tests split live SysEx, invalid data, display
requests, session ownership, watchdog timeouts, and reconnect with a synthetic
clock. It does not measure Android drawing or test the radio. On an Android device/emulator, open the APK, switch
through all four recordings and Song/Live, rotate the screen, and confirm
the scene and controls stay legible and inside the available display.
Physical device verification remains owner bench.

## Connect an FM-1

1. Turn on Bluetooth on Android. On the FM-1, hold **GLO** to open **FM-1 Settings**,
   then choose **Wireless Display** and press **SELECT** to turn it on.
2. Tap **Connect FM-1**, allow **Nearby devices**, and choose your FM-1 from the scan
   results. If another phone or app is already using its Bluetooth MIDI ports, disconnect it first.
3. **FM-1 connected** means it returned both a compatible logical display hello and a
   page. Try Sample, Phrase or Kit on the FM-1 and pin **Song** on the phone.

The app subscribes only while visible. **Disconnect** or leaving the app stops
display requests and returns to Replay. After a disconnect, wait five seconds
before reconnecting so the FM-1 releases its old display subscription. If the
display feed stops, the app clears the live scene and returns to Replay. Older
firmware that only streams pixels is not supported by Android Live yet.

Android uses [MidiManager](https://developer.android.com/reference/android/media/midi/MidiManager)
and requests [Nearby devices](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions)
only when you choose Connect. It sends only the existing FM-1 logical display
request and two-second keepalive, never notes, settings or device writes.

**Owner bench:** Pair with the real FM-1, move controls and watch the phone with
**Song** pinned and unpinned. Disconnect Bluetooth mid-play, wait for the
feed-loss message, then reconnect after the lease. Background the app and confirm
it stops following and returns to Replay. No hardware pairing or latency
measurement was performed for this software slice.
