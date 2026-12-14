package com.circuitbuddy.display;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.pm.PackageManager;
import android.media.midi.MidiDevice;
import android.media.midi.MidiInputPort;
import android.media.midi.MidiManager;
import android.media.midi.MidiOutputPort;
import android.media.midi.MidiReceiver;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;
import android.os.SystemClock;
import android.widget.ArrayAdapter;
import java.io.Closeable;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** Foreground-only BLE MIDI subscription. Never sends notes or device settings. */
final class BleMidiDisplay {
    private static final ParcelUuid MIDI_SERVICE =
            ParcelUuid.fromString("03b80e5a-ede8-4b33-a751-6ce34ec4c700");
    private static final int SCAN_MS = 8_000, POLL_MS = 250;
    private static final int MAX_DEVICES = 16;

    interface Listener {
        void opening();
        int receive(byte[] packet);
        void status(String text);
        void disconnected(String reason);
    }

    private final Activity activity;
    private final Listener listener;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final DisplaySession session = new DisplaySession();
    private final byte[] request = NativeDisplay.displayRequest();
    private final List<BluetoothDevice> candidates = new ArrayList<>();
    private BluetoothLeScanner scanner;
    private ScanCallback scanCallback;
    private AlertDialog chooser;
    private MidiDevice device;
    private MidiInputPort send;
    private MidiOutputPort receive;
    private MidiReceiver receiver;
    private DisplayInbox inbox;
    private boolean foreground;
    private final Runnable scanTimeout = this::endScan;
    private final Runnable poll = this::poll;

    BleMidiDisplay(Activity activity, Listener listener) {
        this.activity = activity;
        this.listener = listener;
    }

    void enterForeground() { foreground = true; }

    void leaveForeground() {
        foreground = false;
        closeChooser();
        if (active()) disconnect("Disconnected");
    }

    boolean active() { return session.state() != DisplaySession.State.IDLE; }

    void choose() {
        if (!foreground || chooser != null || active()) return;
        if (!session.mayOpen(now())) {
            listener.status("Wait five seconds after disconnect, then try again.");
            return;
        }
        PackageManager features = activity.getPackageManager();
        if (!features.hasSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE)
                || !features.hasSystemFeature(PackageManager.FEATURE_MIDI)) {
            listener.status("Bluetooth MIDI is unavailable on this device.");
            return;
        }
        if (!hasPermission()) {
            listener.status("Allow Nearby devices to connect an FM-1.");
            return;
        }

        BluetoothManager bluetooth = activity.getSystemService(BluetoothManager.class);
        try {
            BluetoothAdapter adapter = bluetooth == null ? null : bluetooth.getAdapter();
            scanner = adapter != null && adapter.isEnabled() ? adapter.getBluetoothLeScanner() : null;
            if (scanner == null) {
                listener.status("Turn Bluetooth on to find an FM-1.");
                return;
            }
            candidates.clear();
            ArrayAdapter<String> names = new ArrayAdapter<>(activity, android.R.layout.simple_list_item_1);
            chooser = new AlertDialog.Builder(activity).setTitle("Finding Bluetooth MIDI devices…")
                    .setAdapter(names, (dialog, position) -> {
                        BluetoothDevice selection = candidates.get(position);
                        closeChooser();
                        open(selection);
                    })
                    .setNegativeButton("Cancel", null)
                    .create();
            final AlertDialog current = chooser;
            current.setOnDismissListener(dialog -> {
                if (chooser == current) closeChooser();
            });
            current.show();
            scanCallback = new ScanCallback() {
                @Override public void onScanResult(int type, ScanResult found) {
                    main.post(() -> {
                        if (!foreground || scanCallback != this || chooser != current) return;
                        BluetoothDevice result = found.getDevice();
                        if (candidates.size() == MAX_DEVICES || candidates.contains(result)) return;
                        String name = found.getScanRecord() == null ? null : found.getScanRecord().getDeviceName();
                        candidates.add(result);
                        names.add(name == null || name.trim().isEmpty() ? "Unnamed Bluetooth MIDI" : name);
                    });
                }
                @Override public void onScanFailed(int error) {
                    main.post(() -> {
                        if (scanCallback != this) return;
                        closeChooser();
                        listener.status("Bluetooth scan failed. Try again.");
                    });
                }
            };
            scanner.startScan(List.of(new ScanFilter.Builder().setServiceUuid(MIDI_SERVICE).build()),
                    new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),
                    scanCallback);
            main.postDelayed(scanTimeout, SCAN_MS);
        } catch (SecurityException | IllegalStateException error) {
            closeChooser();
            listener.status("Bluetooth scan unavailable. Check Bluetooth and Nearby devices permissions.");
        }
    }

    private boolean hasPermission() {
        return activity.checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED
                && activity.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    private void stopScan() {
        main.removeCallbacks(scanTimeout);
        BluetoothLeScanner current = scanner;
        ScanCallback callback = scanCallback;
        scanner = null;
        scanCallback = null;
        if (current != null && callback != null) {
            try { current.stopScan(callback); }
            catch (SecurityException | IllegalStateException ignored) { /* Already unavailable. */ }
        }
    }

    private void endScan() {
        stopScan();
        if (chooser != null) chooser.setTitle(candidates.isEmpty()
                ? "No Bluetooth MIDI devices found" : "Choose your FM-1");
    }

    private void closeChooser() {
        stopScan();
        AlertDialog current = chooser;
        chooser = null;
        if (current != null) current.dismiss();
        candidates.clear();
    }

    private void open(BluetoothDevice selection) {
        if (!foreground || !session.mayOpen(now())) return;
        MidiManager midi = activity.getSystemService(MidiManager.class);
        if (midi == null) {
            listener.status("Android MIDI service unavailable.");
            return;
        }
        long token = session.begin(now());
        listener.opening();
        listener.status("Opening Bluetooth MIDI…");
        main.postDelayed(poll, POLL_MS);
        try { midi.openBluetoothDevice(selection, opened -> opened(token, opened), main); }
        catch (SecurityException | IllegalStateException error) {
            disconnect("Bluetooth MIDI could not open.");
        }
    }

    private void opened(long token, MidiDevice opened) {
        if (!foreground || !session.owns(token)) {
            close(opened);
            return;
        }
        if (opened == null) {
            disconnect("Could not connect. Check that the FM-1 is available.");
            return;
        }
        device = opened;
        try {
            if (opened.getInfo().getInputPortCount() == 0 || opened.getInfo().getOutputPortCount() == 0) {
                disconnect("The selected device has no bidirectional MIDI ports.");
                return;
            }
            send = opened.openInputPort(0);
            receive = opened.openOutputPort(0);
            if (send == null || receive == null) {
                disconnect("MIDI ports are busy or unavailable.");
                return;
            }
            DisplayInbox currentInbox = new DisplayInbox();
            inbox = currentInbox;
            receiver = new MidiReceiver() {
                @Override public void onSend(byte[] data, int offset, int count, long timestamp) {
                    if (currentInbox.offer(data, offset, count)) main.post(() -> drain(token, currentInbox));
                }
            };
            receive.connect(receiver);
            if (!session.opened(token, now())) {
                disconnect("Bluetooth MIDI connection timed out.");
                return;
            }
            listener.status("Waiting for the FM-1 display…");
            main.removeCallbacks(poll);
            poll();
        } catch (SecurityException | IllegalStateException error) {
            disconnect("MIDI ports are unavailable.");
        }
    }

    private void drain(long token, DisplayInbox source) {
        if (!foreground || !session.owns(token)) return;
        DisplayInbox.Batch batch = source.drain();
        if (batch.overflow) {
            disconnect("Too much incoming MIDI. Display reset; try reconnecting.");
            return;
        }
        for (byte[] packet : batch.data) accept(token, packet);
    }

    private void accept(long token, byte[] packet) {
        long receivedAt = now();
        if (!foreground || !session.canAccept(token, receivedAt)) return;
        int flags = listener.receive(packet);
        if ((flags & NativeDisplay.UNSUPPORTED) != 0) {
            disconnect("This FM-1 display protocol version is not supported.");
            return;
        }
        DisplaySession.State before = session.state();
        session.feed(token, receivedAt, (flags & NativeDisplay.READY) != 0, (flags & NativeDisplay.UPDATED) != 0);
        if (before != session.state()) listener.status(session.state() == DisplaySession.State.LIVE
                ? "FM-1 connected" : "Waiting for the FM-1 display…");
    }

    private void poll() {
        if (!foreground || !active()) return;
        switch (session.tick(now())) {
            case REQUEST:
                try { send.send(request, 0, request.length); }
                catch (IOException | SecurityException | IllegalStateException error) {
                    disconnect("Could not request the FM-1 display.");
                    return;
                }
                break;
            case OPEN_TIMEOUT:
                disconnect("Bluetooth MIDI connection timed out.");
                return;
            case HELLO_TIMEOUT:
                disconnect("No compatible logical display. Check firmware and Wireless Display.");
                return;
            case FEED_LOST:
                disconnect("FM-1 display feed lost. Connect again to resume.");
                return;
            default: break;
        }
        main.postDelayed(poll, POLL_MS);
    }

    void disconnect(String reason) {
        session.stop(now()); // invalidate queued Android callbacks before closing either port
        main.removeCallbacks(poll);
        if (inbox != null) inbox.close();
        inbox = null;
        if (receive != null && receiver != null) {
            try { receive.disconnect(receiver); }
            catch (IllegalStateException ignored) { /* Endpoint already closed. */ }
        }
        close(receive);
        close(send);
        close(device);
        receiver = null;
        receive = null;
        send = null;
        device = null;
        listener.disconnected(reason);
    }

    private static void close(Closeable endpoint) {
        if (endpoint != null) {
            try { endpoint.close(); }
            catch (IOException | SecurityException ignored) { /* The radio may already be gone. */ }
        }
    }

    private static long now() { return SystemClock.elapsedRealtime(); }
}
