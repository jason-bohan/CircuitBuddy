package com.circuitbuddy.display;

import android.app.Activity;
import android.graphics.Insets;
import android.os.Bundle;
import android.view.WindowInsets;
import android.widget.ArrayAdapter;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.AdapterView;
import android.widget.Button;
import android.widget.TextView;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

public final class MainActivity extends Activity {
    private static final String[] LABELS = {"Sample editor", "Phrase", "Song", "Kit"};
    private static final String[] FIXTURES = {"sample-editor", "phrase", "song", "kit"};
    private DisplayView display;
    private boolean song;
    private TextView status;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        song = state != null && state.getBoolean("song");
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return insets;
        });
        LinearLayout controls = new LinearLayout(this);
        Spinner scenario = new Spinner(this);
        scenario.setContentDescription("Replay recording");
        ArrayAdapter<String> entries = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, LABELS);
        entries.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        scenario.setAdapter(entries);
        Button mode = new Button(this);
        mode.setText(song ? "Live" : "Song");
        status = new TextView(this);
        status.setText("Offline Replay");
        controls.addView(scenario);
        controls.addView(mode);
        controls.addView(status);
        root.addView(controls);
        display = new DisplayView(this);
        display.showSong(song);
        root.addView(display, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        mode.setOnClickListener(view -> {
            song = !song;
            mode.setText(song ? "Live" : "Song");
            display.showSong(song);
        });
        scenario.setId(0x406342);
        scenario.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent, android.view.View item, int position, long id) {
                load(position);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) {}
        });
    }

    private void load(int position) {
        try (InputStream input = getAssets().open("replay/scenario-" + FIXTURES[position] + ".syx")) {
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            byte[] buffer = new byte[256];
            for (int n; (n = input.read(buffer)) != -1;) data.write(buffer, 0, n);
            boolean ready = display.replay(data.toByteArray());
            display.setContentDescription("Recorded FM-1 " + LABELS[position]);
            status.setText(ready ? "Offline Replay" : "No logical display data");
        } catch (IOException error) {
            display.replay(new byte[0]);
            status.setText("Recording unavailable");
        }
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("song", song);
        super.onSaveInstanceState(state);
    }

    @Override protected void onDestroy() {
        if (display != null) display.dispose();
        super.onDestroy();
    }
}
