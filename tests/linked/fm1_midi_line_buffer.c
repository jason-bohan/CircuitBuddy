/* Test-only LD_PRELOAD shim for the linked route rig (#544).
 *
 * STOPGAP: the FM-1 host (platform/fm1-base/host/plat_host.c) logs every
 * non-SysEx MIDI packet it sends to OUTDIR/midi_out.txt, but block-buffered,
 * so tests/linked/chain.py could only read it at exit. This shim makes that one
 * file line-buffered so the rig can pass notes and CCs to the bridge as they go.
 * The cleaner fix is upstream in fm1-base: flush midi_log per packet in --serve
 * mode (or print the packets as lines in "run" output, like "sx"), then delete
 * this file. Linux only (LD_PRELOAD, dlsym RTLD_NEXT). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>

static FILE *lined(FILE *f, const char *path)
{
    size_t n = path ? strlen(path) : 0;
    if (f && n >= 12 && !strcmp(path + n - 12, "midi_out.txt"))
        setvbuf(f, 0, _IOLBF, 0);
    return f;
}

FILE *fopen(const char *path, const char *mode)
{
    static FILE *(*real)(const char *, const char *);
    if (!real)
        real = (FILE *(*)(const char *, const char *))dlsym(RTLD_NEXT, "fopen");
    return lined(real(path, mode), path);
}

FILE *fopen64(const char *path, const char *mode)
{
    static FILE *(*real)(const char *, const char *);
    if (!real)
        real = (FILE *(*)(const char *, const char *))dlsym(RTLD_NEXT, "fopen64");
    return lined(real(path, mode), path);
}
