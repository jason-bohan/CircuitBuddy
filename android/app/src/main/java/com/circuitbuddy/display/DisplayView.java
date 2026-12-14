package com.circuitbuddy.display;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Typeface;
import android.text.TextUtils;
import android.text.TextPaint;
import android.view.View;

final class DisplayView extends View {
    private final NativeDisplay decoder = new NativeDisplay();
    private final TextPaint ink = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private Canvas canvas;
    private boolean song;
    private boolean ready;

    DisplayView(Context context) {
        super(context);
        ink.setStrokeCap(Paint.Cap.ROUND);
        ink.setStrokeJoin(Paint.Join.ROUND);
        ink.setTypeface(Typeface.createFromAsset(context.getAssets(), "fonts/BarlowSemiCondensed-SemiBold.ttf"));
        setContentDescription("FM-1 recorded display");
    }

    boolean replay(byte[] bytes) {
        ready = decoder.replay(bytes);
        invalidate();
        return ready;
    }
    void startLive() {
        decoder.startLive();
        ready = false;
        invalidate();
    }

    int receiveLive(byte[] bytes) {
        final int flags = decoder.receiveLive(bytes);
        final boolean wasReady = ready;
        ready = (flags & NativeDisplay.READY) != 0;
        if (ready != wasReady || (flags & NativeDisplay.UPDATED) != 0) postInvalidateOnAnimation();
        return flags;
    }

    void showSong(boolean enabled) { song = enabled; invalidate(); }
    void dispose() { ready = false; decoder.close(); }

    @Override protected void onDraw(Canvas target) {
        super.onDraw(target);
        target.drawColor(0xff000000);
        if (!ready) return;
        float scale = Math.min(getWidth() / 844f, getHeight() / 390f);
        if (scale <= 0) return;
        int saved = target.save();
        target.translate((getWidth() - 844 * scale) / 2, (getHeight() - 390 * scale) / 2);
        target.scale(scale, scale);
        target.clipRect(0, 0, 844, 390);
        canvas = target;
        try { decoder.draw(this, song); }
        finally { canvas = null; target.restoreToCount(saved); }
    }

    private void style(int rgb, Paint.Style style) {
        ink.setColor(0xff000000 | rgb);
        ink.setStyle(style);
    }

    // Primitive callbacks from CBCanvas, while onDraw owns the Canvas.
    void box(float x, float y, float w, float h, float radius, int rgb) {
        style(rgb, Paint.Style.FILL);
        radius = Math.min(radius, Math.min(w, h) / 2);
        canvas.drawRoundRect(x, y, x + w, y + h, radius, radius, ink);
    }
    void label(float x, float y, float width, float size, int rgb, String text) {
        style(rgb, Paint.Style.FILL);
        ink.setTextSize(size);
        CharSequence fitted = TextUtils.ellipsize(text, ink, width, TextUtils.TruncateAt.END);
        canvas.drawText(fitted, 0, fitted.length(), x, y - ink.ascent(), ink);
    }
    float textWidth(float size, String text) {
        ink.setTextSize(size);
        return (float)Math.ceil(ink.measureText(text));
    }
    void arc(float x, float y, float radius, float from, float to, int rgb) {
        style(rgb, Paint.Style.STROKE);
        ink.setStrokeWidth(3);
        canvas.drawArc(x - radius, y - radius, x + radius, y + radius,
                (float)Math.toDegrees(from), (float)Math.toDegrees(to - from), false, ink);
    }
    void polygon(float[] xy, int count, int rgb) {
        points(xy, count);
        path.close();
        style(rgb, Paint.Style.FILL);
        canvas.drawPath(path, ink);
    }
    void stroke(float[] xy, int count, float width, int rgb) {
        points(xy, count);
        style(rgb, Paint.Style.STROKE);
        ink.setStrokeWidth(width);
        canvas.drawPath(path, ink);
    }
    private void points(float[] xy, int count) {
        path.rewind();
        path.moveTo(xy[0], xy[1]);
        for (int i = 1; i < count; ++i) path.lineTo(xy[i * 2], xy[i * 2 + 1]);
    }
}
