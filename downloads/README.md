# CircuitBuddy Display for iPhone

[Download the Xcode project ZIP](https://raw.githubusercontent.com/jason-bohan/CircuitBuddy/main/downloads/CircuitBuddyDisplay-Xcode.zip)

1. On a Mac, unzip the file and open `ios/CircuitBuddyDisplay.xcodeproj` in Xcode.
2. Connect your iPhone and choose **Personal Team** under **Signing & Capabilities**.
3. Select your iPhone and click **Run**. Enable Developer Mode if prompted.

Keep the extracted folder together. The project includes the font and the assets it needs to build. This is a source download, not an installable IPA or TestFlight build. Free Personal Team signing does not require a paid developer membership; Apple may require reinstalling from Xcode after seven days. See [Apple's Personal Team guide](https://developer.apple.com/help/account/basics/about-your-developer-account/).

Source commit: `207ce29b1cc048df277102d64bcd22dbac2301a0`
SHA-256: `d06ddafe1822b8cea6c2e707626da0a62f660c2f80ca27dfedf0c58ee8c62a0b`

**Maintainers:** after committing app or included asset changes, run `python tools/package_iphone_source.py pack --source HEAD` from a checkout with the pinned `platform/fm1-base` submodule. Commit the refreshed ZIP and README. `python tools/package_iphone_source.py verify` checks the actual download against the checkout, and the unsigned iOS CI builds that extracted copy rather than silently using the repository source.
