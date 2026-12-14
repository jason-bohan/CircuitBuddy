package com.circuitbuddy.display;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Host JVM proof of JNI callbacks and the actual four shared scene streams. */
public final class ReplaySmoke {
    public static void main(String[] args) throws Exception {
        Set<List<String>> views = new HashSet<>();
        try (NativeDisplay display = new NativeDisplay()) {
            for (String name : new String[]{"sample-editor", "phrase", "song", "kit"}) {
                byte[] src = Files.readAllBytes(Path.of(args[0], "scenario-" + name + ".syx"));
                if (!display.replay(src)) throw new AssertionError("No display: " + name);
                DisplayView live = new DisplayView();
                display.draw(live, false);
                DisplayView song = new DisplayView();
                display.draw(song, true);
                if (live.primitives == 0 || song.primitives == 0 || live.labels.size() < 3 || song.labels.size() < 3) {
                    throw new AssertionError("Empty scene: " + name + " " + live.labels);
                }
                if (!views.add(List.copyOf(live.labels))) throw new AssertionError("Duplicate scene: " + name);
                if (!String.join(" ", song.labels).contains("SONG")) throw new AssertionError("Song toggle: " + song.labels);
                if (display.replay(new byte[0])) throw new AssertionError("Accepted empty stream");
                DisplayView cleared = new DisplayView();
                display.draw(cleared, false);
                if (cleared.primitives != 0) throw new AssertionError("Stale scene after replay reset");
                System.out.println(name + ": " + live.labels.get(0) + " (" + live.primitives + " primitives)");
            }
        }
    }
}

/* Android's Canvas is not on a host JVM. Record the exact commands the Android view draws. */
final class DisplayView {
    final List<String> labels = new ArrayList<>();
    int primitives;
    void box(float x, float y, float w, float h, float r, int rgb) { primitives++; }
    void label(float x, float y, float w, float size, int rgb, String text) { labels.add(text); }
    void arc(float x, float y, float r, float from, float to, int rgb) { primitives++; }
    float textWidth(float size, String text) { return text.length() * size * .6f; }
    void polygon(float[] points, int count, int rgb) { checkPoints(points, count); primitives++; }
    void stroke(float[] points, int count, float width, int rgb) { checkPoints(points, count); primitives++; }
    private void checkPoints(float[] points, int count) {
        if (count == 0 || points.length != count * 2) throw new AssertionError("Bad points");
    }
}
