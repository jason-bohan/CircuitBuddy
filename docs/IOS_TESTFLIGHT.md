# CircuitBuddy Display: private TestFlight preflight

The [iOS build workflow](../.github/workflows/ios-build.yml) compiles an **unsigned iPhoneOS Release** on GitHub's [macOS 26 runner](https://github.com/actions/runner-images/blob/main/images/macos/macos-26-Readme.md). It checks an arm64 iPhone executable, processed Info.plist, version and Bluetooth text, and the bundled Barlow font and its OFL license. It does not use a signing identity, create an archive, produce an installable build, contact App Store Connect, or invite testers. Green CI means those build checks passed, not that the app can pair, install or be distributed.

## Current project and release gates

| Item | Current checkout | Before TestFlight |
| --- | --- | --- |
| Target | [CircuitBuddyDisplay](../ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj), iPhone, both landscape orientations, deployment target iOS 17.0. | Verify on a real iPhone before inviting testers. SDK used to build is separate from the minimum version the app supports. |
| Build toolchain | CI checks Xcode and iPhoneOS SDK against Apple's minimum. | [Apple's upload requirements](https://developer.apple.com/support/upcoming-requirements/) require Xcode 26 or later and the iOS 26 SDK minimum since April 28, 2026. Recheck before upload. |
| App identity | `org.circuitbuddy.display`; no team selected in source. | Use an Apple Developer Program team, confirm or register an available explicit bundle ID and create the matching [App Store Connect app record](https://developer.apple.com/help/app-store-connect/create-an-app-record/add-a-new-app/). Do not assume the current ID is reserved. |
| Version | `1.0 (1)` in [Info.plist](../ios/CircuitBuddyDisplay/Info.plist). | Check against uploaded builds and increment the build number for subsequent uploads. |
| Icon | No AppIcon set or icon asset is present. | Add and validate the [app icon](https://developer.apple.com/documentation/xcode/configuring-your-app-icon/) before the first upload. |
| Bluetooth MIDI | Apple Bluetooth MIDI picker, CoreMIDI input/output and purpose text are in the target. The Barlow resources come from the pinned `platform/fm1-base` submodule. | Verify pairing, permission denial/recovery and display traffic on physical devices. The owner answers any Apple export compliance questions as applicable; this workflow makes no declaration. |

To reproduce the compile gate on a Mac with the required Xcode:

```sh
git submodule update --init platform/fm1-base
xcodebuild -version
xcrun --sdk iphoneos --show-sdk-version
xcodebuild -project ios/CircuitBuddyDisplay.xcodeproj \
  -target CircuitBuddyDisplay -configuration Release -sdk iphoneos \
  CONFIGURATION_BUILD_DIR="${TMPDIR:-/tmp}/circuitbuddy-ios" \
  CODE_SIGNING_ALLOWED=NO build
```

## Owner-only upload and invite

1. On your Mac, open the project in Xcode. Select your team in Signing & Capabilities and make the intended bundle ID, icon, version and build number match the release gates above. Keep Apple credentials, certificates and keys out of the repository and CI.
2. Use the iOS device destination, archive in Xcode, then validate and [upload through Organizer](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/) under the owner's account. Check processing, beta details and any compliance prompts in App Store Connect. **Internal Only** is suitable only if the same build will never be used for external testers or the App Store.
3. For an internal beta, [create an internal group and invite eligible team users](https://developer.apple.com/help/app-store-connect/test-a-beta-version/add-internal-testers/). Apple permits up to 100 internal testers with App Store Connect access; invitees open TestFlight on their iPhone, and a build is available for up to 90 days.
4. For friends or other testers who don't already belong on the App Store Connect team, use an [external TestFlight group with email invitations](https://developer.apple.com/help/app-store-connect/test-a-beta-version/invite-external-testers/), not team access. Submit for TestFlight Beta App Review as required, and leave public-link invitations off for a private beta. TestFlight distribution is not a public App Store release.

## First iPhone check

Record app version/build, iPhone/iOS, FM‑1 firmware, and what happened. Use the [native iPhone verification checklist](SECOND_SCREEN.md#native-iphone-verification) for detailed display cases.

- **Launch and pairing.** Install through TestFlight, open in both landscape orientations, and confirm legible Barlow text and safe margins. Deny Bluetooth once; verify the app has a useful recovery path, then grant access and pair to the intended FM‑1. Check the display updates, not just that Bluetooth reports connected.
- **Live vs Song and timing.** Play and stop on the instruments; verify current page, Song/Live navigation, playhead, load/dropout counters and the views supported by that FM‑1 build. Turn a visible parameter and verify the correct value changes. Test audio separately on the instruments; the iPhone app is the display.
- **Recovery.** Background and reopen the app, disconnect/reconnect Bluetooth, and verify that stale display state gives way to the current track without requiring a reboot. If testing older supported firmware, confirm the pixel-stream fallback separately.
- **Report.** Note expected/actual behavior, reproduction steps and a screenshot or TestFlight feedback if useful. A passing compile never substitutes for these device checks.

No signing, Apple account changes, TestFlight upload, tester invitations, or device tests were done as part of this preflight.
