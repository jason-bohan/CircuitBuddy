/* SPDX-License-Identifier: MPL-2.0 */
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "LogicalScene.h"
#include "LogicalState.h"

#define NATIVE(name) Java_com_circuitbuddy_display_NativeDisplay_##name

typedef struct {
    JNIEnv *env;
    jobject view;
    jmethodID box, label, arc, polygon, width, stroke;
} Target;

enum { LIVE_READY = 1, LIVE_UPDATED = 2, LIVE_UNSUPPORTED = 4, LIVE_FRAME_MAX = 66 };
/* Highest page sent by the v1 FM-1 protocol: CB_FORMANT in firmware/app.c. */
enum { LIVE_V1_FORMANT_PAGE = 17 };
typedef struct {
    CBLogicalState decoded;
    uint8_t frame[LIVE_FRAME_MAX];
    size_t used;
    bool live, hello, page, unsupported;
} Screen;

static void reset_screen(Screen *s, bool live) {
    memset(s, 0, sizeof(*s));
    cb_logical_reset(&s->decoded);
    s->live = live;
}

/* Bound and validate live framing before handing a complete packet to the shared
 * decoder. It also handles Replay, which keeps the existing stream behavior. */
static unsigned live_frame(Screen *s) {
    const uint8_t *p = s->frame;
    size_t n = s->used;
    if (n < 6 || p[1] != 0x7D || p[2] != 'F' || p[3] != 'S') return 0;
    if (p[4] == CB_MSG_HELLO) {
        if (n != 8) return 0;
        cb_logical_reset(&s->decoded);
        s->page = false;
        s->hello = p[5] == 1;
        s->unsupported = !s->hello;
        if (s->hello) cb_logical_receive(&s->decoded, p, n);
        return 0;
    }
    if (!s->hello || s->unsupported) return 0;
    if (p[4] == CB_MSG_PAGE) {
        /* Track zero means no active lane; unknown pages do not renew the feed. */
        if (n != 11 || p[5] > LIVE_V1_FORMANT_PAGE || p[6] > CB_TRACKS) return 0;
        s->page = cb_logical_receive(&s->decoded, p, n) != 0;
        return s->page;
    }
    return s->page ? cb_logical_receive(&s->decoded, p, n) : 0;
}

static unsigned live_byte(Screen *s, uint8_t byte) {
    if (byte >= 0xF8 || s->unsupported) return 0;
    if (byte == 0xF0) {
        s->frame[0] = byte; s->used = 1;
        return 0;
    }
    if (!s->used) return 0;
    if (s->used >= sizeof(s->frame) || (byte >= 0x80 && byte != 0xF7)) {
        s->used = 0;
        return 0;
    }
    s->frame[s->used++] = byte;
    if (byte != 0xF7) return 0;
    unsigned updated = live_frame(s);
    s->used = 0;
    return updated;
}

static unsigned ready(Target *t) { return !(*t->env)->ExceptionCheck(t->env); }

static void box(void *ctx, float x, float y, float w, float h, float r, unsigned rgb) {
    Target *t = ctx;
    if (ready(t)) (*t->env)->CallVoidMethod(t->env, t->view, t->box, x, y, w, h, r, (jint)rgb);
}
static void label(void *ctx, float x, float y, float w, float size, unsigned rgb, const char *text) {
    Target *t = ctx;
    if (!ready(t)) return;
    JNIEnv *env = t->env;
    jstring value = (*env)->NewStringUTF(env, text);
    if (!value) return;
    (*env)->CallVoidMethod(env, t->view, t->label, x, y, w, size, (jint)rgb, value);
    (*env)->DeleteLocalRef(env, value);
}
static float width(void *ctx, float size, const char *text) {
    Target *t = ctx;
    if (!ready(t)) return 0;
    JNIEnv *env = t->env;
    jstring value = (*env)->NewStringUTF(env, text);
    if (!value) return 0;
    float result = (*env)->CallFloatMethod(env, t->view, t->width, size, value);
    (*env)->DeleteLocalRef(env, value);
    return result;
}
static void arc(void *ctx, float x, float y, float r, float from, float to, unsigned rgb) {
    Target *t = ctx;
    if (ready(t)) (*t->env)->CallVoidMethod(t->env, t->view, t->arc, x, y, r, from, to, (jint)rgb);
}
static jfloatArray points(Target *t, const float *xy, unsigned count) {
    if (!count || count > INT32_MAX / 2 || !ready(t)) return NULL;
    JNIEnv *env = t->env;
    jsize length = (jsize)(count * 2);
    jfloatArray floats = (*env)->NewFloatArray(env, length);
    if (floats) (*env)->SetFloatArrayRegion(env, floats, 0, length, xy);
    return floats;
}
static void polygon(void *ctx, const float *xy, unsigned count, unsigned rgb) {
    Target *t = ctx;
    JNIEnv *env = t->env;
    jfloatArray data = points(t, xy, count);
    if (!data) return;
    if (ready(t)) (*env)->CallVoidMethod(env, t->view, t->polygon, data, (jint)count, (jint)rgb);
    (*env)->DeleteLocalRef(env, data);
}
static void stroke(void *ctx, const float *xy, unsigned count, float weight, unsigned rgb) {
    Target *t = ctx;
    JNIEnv *env = t->env;
    jfloatArray data = points(t, xy, count);
    if (!data) return;
    if (ready(t)) (*env)->CallVoidMethod(env, t->view, t->stroke, data, (jint)count, weight, (jint)rgb);
    (*env)->DeleteLocalRef(env, data);
}

JNIEXPORT jlong JNICALL NATIVE(create)(JNIEnv *env, jclass cls) {
    (void)env; (void)cls;
    Screen *s = calloc(1, sizeof(*s));
    if (s) reset_screen(s, false);
    return (jlong)(intptr_t)s;
}
JNIEXPORT void JNICALL NATIVE(destroy)(JNIEnv *env, jclass cls, jlong handle) {
    (void)env; (void)cls;
    free((void *)(intptr_t)handle);
}
JNIEXPORT jboolean JNICALL NATIVE(replay)(JNIEnv *env, jclass cls, jlong handle, jbyteArray data) {
    (void)cls;
    Screen *screen = (Screen *)(intptr_t)handle;
    if (!screen) return JNI_FALSE;
    reset_screen(screen, false);
    CBLogicalState *s = &screen->decoded;
    if (!data) return JNI_FALSE;
    jsize length = (*env)->GetArrayLength(env, data);
    /* Deliberately stream in small chunks, including mid-SysEx boundaries. */
    jbyte bytes[17];
    for (jsize i = 0; i < length;) {
        jsize n = length - i < (jsize)sizeof bytes ? length - i : (jsize)sizeof bytes;
        (*env)->GetByteArrayRegion(env, data, i, n, bytes);
        if ((*env)->ExceptionCheck(env)) return JNI_FALSE;
        cb_logical_receive(s, (const uint8_t *)bytes, (size_t)n);
        i += n;
    }
    return s->logical && s->updates > 1 ? JNI_TRUE : JNI_FALSE;
}
JNIEXPORT void JNICALL NATIVE(startLive)(JNIEnv *env, jclass cls, jlong handle) {
    (void)env; (void)cls;
    Screen *s = (Screen *)(intptr_t)handle;
    if (s) reset_screen(s, true);
}

JNIEXPORT jint JNICALL NATIVE(receiveLive)(JNIEnv *env, jclass cls, jlong handle, jbyteArray data) {
    (void)cls;
    Screen *s = (Screen *)(intptr_t)handle;
    if (!s || !s->live || !data) return 0;
    unsigned updated = 0;
    jbyte bytes[64];
    jsize length = (*env)->GetArrayLength(env, data);
    for (jsize i = 0; i < length;) {
        jsize n = length - i < (jsize)sizeof bytes ? length - i : (jsize)sizeof bytes;
        (*env)->GetByteArrayRegion(env, data, i, n, bytes);
        if ((*env)->ExceptionCheck(env)) return 0;
        for (jsize j = 0; j < n; j++) updated |= live_byte(s, (uint8_t)bytes[j]);
        i += n;
    }
    if (s->unsupported) return LIVE_UNSUPPORTED;
    return s->page ? LIVE_READY | (updated ? LIVE_UPDATED : 0) : 0;
}

JNIEXPORT jbyteArray JNICALL NATIVE(displayRequest)(JNIEnv *env, jclass cls) {
    (void)cls;
    jsize n = sizeof(cb_logical_request);
    jbyteArray bytes = (*env)->NewByteArray(env, n);
    if (bytes) (*env)->SetByteArrayRegion(env, bytes, 0, n, (const jbyte *)cb_logical_request);
    return bytes;
}

JNIEXPORT void JNICALL NATIVE(draw)(JNIEnv *env, jclass cls, jlong handle, jobject view, jboolean song) {
    (void)cls;
    const Screen *screen = (const Screen *)(intptr_t)handle;
    if (!screen || !view) return;
    const CBLogicalState *s = &screen->decoded;
    if (screen->live ? !screen->page : (!s->logical || s->updates <= 1)) return;
    jclass type = (*env)->GetObjectClass(env, view);
    if (!type) return;
    Target t = {.env = env, .view = view};
#define METHOD(field, name, signature) \
    t.field = (*env)->GetMethodID(env, type, name, signature); \
    if (!t.field) return
    METHOD(box, "box", "(FFFFFI)V");
    METHOD(label, "label", "(FFFFILjava/lang/String;)V");
    METHOD(arc, "arc", "(FFFFFI)V");
    METHOD(polygon, "polygon", "([FII)V");
    METHOD(width, "textWidth", "(FLjava/lang/String;)F");
    METHOD(stroke, "stroke", "([FIFI)V");
#undef METHOD
    const CBCanvas canvas = {&t, box, label, arc, polygon, width, stroke};
    cb_draw_scene(&canvas, s, song);
}
