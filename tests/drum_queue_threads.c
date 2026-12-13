/* One producer publishes eight one-frame impulses per batch while the audio
 * thread renders. Each bit identifies a sound, independent of scheduling. */
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>

int kit_hit(const int16_t *, uint32_t, unsigned);
void kit_render(int16_t *, unsigned);
void kit_clear(void);

enum { BATCHES = 2000 };
static atomic_uint completed;
static int16_t pcm[] = {1,2,4,8,16,32,64,128};

static void *producer(void *unused) {
    (void)unused;
    for (unsigned batch=0; batch<BATCHES; batch++) {
        while (atomic_load_explicit(&completed,memory_order_acquire)!=batch) sched_yield();
        for (unsigned i=0;i<8;i++) {
            assert(kit_hit(&pcm[i],1,127));
            if (i==3) sched_yield();
        }
    }
    return 0;
}

int main(void) {
    pthread_t thread;
    int16_t out[37];
    assert(kit_hit(pcm,1,127));
    kit_clear();
    kit_render(out,37);
    for(unsigned f=0;f<37;f++) assert(out[f]==0);

    assert(!pthread_create(&thread,0,producer,0));
    for(unsigned batch=0;batch<BATCHES;batch++) {
        unsigned heard=0;
        while(heard!=255) {
            kit_render(out,37);
            unsigned hits=(unsigned)out[0];
            assert(hits<=255 && !(heard & hits));
            heard |= hits;
            for(unsigned f=1;f<37;f++) assert(out[f]==0);
            if(!hits) sched_yield();
        }
        atomic_store_explicit(&completed,batch+1,memory_order_release);
    }
    assert(!pthread_join(thread,0));
    return 0;
}
