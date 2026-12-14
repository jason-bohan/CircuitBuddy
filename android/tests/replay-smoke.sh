#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")"/../.. && pwd)
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
jdk=${JAVA_HOME:-$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")}
java_src=$root/android/app/src/main/java/com/circuitbuddy/display
shared=$root/ios/CircuitBuddyDisplay
"$jdk/bin/javac" -d "$temp" "$java_src/NativeDisplay.java" "$java_src/DisplaySession.java" "$java_src/DisplayInbox.java" \
  "$root/android/tests/com/circuitbuddy/display/ReplaySmoke.java" \
  "$root/android/tests/com/circuitbuddy/display/LiveDisplaySmoke.java"
cc -std=c11 -Wall -Wextra -Werror -shared -fPIC \
  -I"$jdk/include" -I"$jdk/include/linux" -I"$shared" \
  "$root/android/app/src/main/cpp/display-jni.c" \
  "$shared/LogicalState.c" "$shared/LogicalScene.c" -lm -o "$temp/libcircuitbuddy_display.so"
"$jdk/bin/java" -Xcheck:jni -Djava.library.path="$temp" -cp "$temp" \
  com.circuitbuddy.display.ReplaySmoke "$root/design/second-screen"

"$jdk/bin/java" -Xcheck:jni -Djava.library.path="$temp" -cp "$temp" \
  com.circuitbuddy.display.LiveDisplaySmoke
