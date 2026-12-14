/* SPDX-License-Identifier: MPL-2.0 */
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include "LogicalScene.h"
#include "LogicalState.h"

#define NATIVE(name) Java_com_circuitbuddy_display_NativeDisplay_##name

typedef struct {
    JNIEnv *env;
    jobject view;
    jmethodID box, label, arc, polygon, width, stroke;
} Target;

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
    CBLogicalState *s = calloc(1, sizeof(*s));
    if (s) cb_logical_reset(s);
    return (jlong)(intptr_t)s;
}
JNIEXPORT void JNICALL NATIVE(destroy)(JNIEnv *env, jclass cls, jlong handle) {
    (void)env; (void)cls;
    free((void *)(intptr_t)handle);
}
JNIEXPORT jboolean JNICALL NATIVE(replay)(JNIEnv *env, jclass cls, jlong handle, jbyteArray data) {
    (void)cls;
    CBLogicalState *s = (CBLogicalState *)(intptr_t)handle;
    if (!s) return JNI_FALSE;
    cb_logical_reset(s);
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
JNIEXPORT void JNICALL NATIVE(draw)(JNIEnv *env, jclass cls, jlong handle, jobject view, jboolean song) {
    (void)cls;
    const CBLogicalState *s = (CBLogicalState *)(intptr_t)handle;
    if (!s || !s->logical || s->updates <= 1 || !view) return;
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
