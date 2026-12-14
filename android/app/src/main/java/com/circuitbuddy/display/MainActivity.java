package com.circuitbuddy.display;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.os.Bundle;
import android.view.View;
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
    private static final int NEARBY_REQUEST = 1;
    private DisplayView display;
    private BleMidiDisplay connection;
    private Spinner scenario;
    private Button connect;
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
        scenario = new Spinner(this);
        scenario.setContentDescription("Replay recording");
        ArrayAdapter<String> entries = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, LABELS);
        entries.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        scenario.setAdapter(entries);
        Button mode = new Button(this);
        mode.setText(song ? "Live" : "Song");
        connect = new Button(this);
        connect.setText("Connect FM-1");
        status = new TextView(this);
        status.setMaxLines(2);
        status.setText("Offline Replay");
        controls.addView(scenario);
        controls.addView(mode);
        controls.addView(connect);
        controls.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
        root.addView(controls);
        display = new DisplayView(this);
        display.showSong(song);
        connection = new BleMidiDisplay(this, new BleMidiDisplay.Listener() {
            @Override public void opening() {
                display.startLive();
                display.setContentDescription("Live FM-1 display");
                scenario.setVisibility(View.GONE);
                connect.setText("Disconnect");
            }
            @Override public int receive(byte[] packet) { return display.receiveLive(packet); }
            @Override public void status(String text) { status.setText(text); }
            @Override public void disconnected(String reason) {
                scenario.setVisibility(View.VISIBLE);
                connect.setText("Connect FM-1");
                load(Math.max(0, scenario.getSelectedItemPosition()));
                status.setText(reason + " · Offline Replay");
            }
        });
        connect.setOnClickListener(view -> connectOrDisconnect());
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
                if (!connection.active()) load(position);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) {}
        });
    }

    private boolean nearbyAllowed() {
        return checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED
                && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    private void connectOrDisconnect() {
        if (connection.active()) connection.disconnect("Disconnected");
        else if (nearbyAllowed()) connection.choose();
        else requestPermissions(new String[]{Manifest.permission.BLUETOOTH_SCAN,
                Manifest.permission.BLUETOOTH_CONNECT}, NEARBY_REQUEST);
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] result) {
        super.onRequestPermissionsResult(requestCode, permissions, result);
        if (requestCode != NEARBY_REQUEST) return;
        if (nearbyAllowed()) connection.choose();
        else status.setText("Nearby devices not allowed · Offline Replay");
    }

    @Override protected void onStart() {
        super.onStart();
        connection.enterForeground();
    }

    @Override protected void onStop() {
        connection.leaveForeground();
        super.onStop();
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
