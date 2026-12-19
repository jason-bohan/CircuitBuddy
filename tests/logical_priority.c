/* Next playable slice 8: knob values and short button feedback jump ahead of the
   waveform, peaks and phrase transfers, and the interrupted transfer still finishes.
   Drives the real firmware sender (firmware/phone-display.h) and the iPhone decoder
   through the bounded link in logical_pressure.c. Units are send steps (one call of
   phone_logical_step, i.e. one firmware frame) and USB-MIDI packets of 3 bytes.

   Build with -DPL_REPORT_ONLY to print the numbers without asserting the bounds
   (that is how the "before" column in docs/DISPLAY_FEEDBACK.md was measured). */
#define main previous_pressure_main
#include "logical_pressure.c"
#undef main
#include <stdio.h>
#include <stddef.h>

enum { ROOM = 24 }; /* packets per step: one 20-packet phrase fragment fits, two don't */
static unsigned used_packets;

static void step_room(unsigned room){
    send_frame(1,room);
    used_packets+=room-free_slots[1];
}
static void settle(void){for(unsigned i=0;i<8;i++)step_room(400);}

/* Everything the viewer draws, with the bookkeeping and stale tails cleared. */
static CBLogicalState drawn(const CBLogicalState *s){
    CBLogicalState d=*s;
    d.revision=0;d.features=0; /* HELLO-time flag, not live state */
    d.updates=0;d.used=0;d.in_sysex=0;memset(d.buf,0,sizeof d.buf);
    size_t t=strlen(d.title);memset(d.title+t,0,sizeof d.title-t);
    for(unsigned i=d.peaks_known;i<CB_PEAK_BINS;i++)d.peaks[i][0]=d.peaks[i][1]=0;
    if(d.page==CB_DRUM || d.page==CB_KIT){ /* ENGINE outlives a page in both decoders; these pages don't draw it */
        d.has_engine=d.has_chord=d.has_organ=d.has_fm=d.has_bass=0;
        d.scan=d.chorus=d.tone=d.cutoff=d.resonance=d.poly=d.arp=0;
        d.chord_quality=d.chord_voicing=d.chord_strum=d.chord_root=d.organ_stops=d.organ_speed=0;
        d.fm_ratio=d.fm_depth=d.fm_feedback=d.fm_decay=0;
        d.bass_envmod=d.bass_decay=d.bass_accent=d.bass_drive=d.bass_wave=d.bass_slide=d.bass_preset=0;
    }
    for(unsigned p=0;p<CB_TRACKS;p++){size_t n=strlen(d.kit_name[p]);memset(d.kit_name[p]+n,0,sizeof d.kit_name[p]-n);}
    if(d.page!=CB_KIT){d.kit_hit=d.kit_selected=0;}
    return d;
}
/* Compare decoded values, not object representations: assigning a CBNote or
   CBLogicalState may copy or leave padding depending on the compiler. */
static int same_drawn(const CBLogicalState *a,const CBLogicalState *b){
#define FIELD(f) do { if(a->f!=b->f)return 0; } while(0)
#define BYTES(f) do { if(memcmp(a->f,b->f,sizeof a->f))return 0; } while(0)
    FIELD(logical);FIELD(version);FIELD(page);FIELD(track);FIELD(engine);BYTES(title);
    FIELD(k1_label);FIELD(k1_value);FIELD(k2_label);FIELD(k2_value);
    FIELD(k1_number);FIELD(k2_number);
    FIELD(bar_origin);FIELD(playing);FIELD(record_mode);FIELD(bar);FIELD(step);FIELD(tick);FIELD(bpm_x10);
    FIELD(has_engine);FIELD(scan);FIELD(chorus);FIELD(tone);FIELD(cutoff);FIELD(resonance);FIELD(poly);FIELD(arp);
    FIELD(has_chord);FIELD(chord_quality);FIELD(chord_voicing);FIELD(chord_strum);FIELD(chord_root);
    FIELD(has_organ);FIELD(organ_stops);FIELD(organ_speed);
    FIELD(has_fm);FIELD(fm_ratio);FIELD(fm_depth);FIELD(fm_feedback);FIELD(fm_decay);
    FIELD(has_bass);FIELD(bass_envmod);FIELD(bass_decay);FIELD(bass_accent);FIELD(bass_drive);FIELD(bass_wave);FIELD(bass_slide);FIELD(bass_preset);
    FIELD(has_status);FIELD(cpu_pct);FIELD(xruns);
    FIELD(trim_in);FIELD(trim_out);FIELD(loop_in);FIELD(loop_out);FIELD(duration_ms);FIELD(active_pair);FIELD(fine);
    BYTES(peaks);FIELD(peaks_known);FIELD(cursor);FIELD(view_in);FIELD(view_out);
    FIELD(dest_pad);FIELD(dest_name);FIELD(dest_state);
    FIELD(phrase_track);FIELD(phrase_bars);FIELD(note_count);
    for(unsigned i=0;i<a->note_count;i++){
        FIELD(notes[i].start);FIELD(notes[i].length);FIELD(notes[i].pitch);
        FIELD(notes[i].velocity);FIELD(notes[i].flags);
    }
    for(unsigned i=0;i<CB_TRACKS;i++){
        FIELD(rack[i].engine);FIELD(rack[i].bars);FIELD(rack[i].state);
    }
    FIELD(kit_held);FIELD(kit_hit);FIELD(kit_selected);BYTES(kit_colour);BYTES(kit_name);
    FIELD(kit_wave_mask);BYTES(kit_wave);
#undef FIELD
#undef BYTES
    return 1;
}
/* A viewer that connects now, with unlimited room, must draw exactly what the
   interrupted viewer ends with. */
static int matches_full_snapshot(void){
    static struct logical_view fresh;
    memset(&fresh,0,sizeof fresh);
    cb_logical_reset(&sinks[0]);
    for(unsigned i=0;i<8;i++){free_slots[0]=400;phone_logical_step(&fresh,TO_USB);}
    CBLogicalState a=drawn(&sinks[0]),b=drawn(&sinks[1]);
#ifdef PL_DEBUG
    if(!same_drawn(&a,&b))fprintf(stderr,"page %u/%u notes %u/%u scan %u/%u bar %u/%u bars %u/%u title [%s]/[%s] step %u/%u\n",
        a.page,b.page,a.note_count,b.note_count,a.scan,b.scan,a.bar,b.bar,a.phrase_bars,b.phrase_bars,a.title,b.title,a.step,b.step);
#endif
    return same_drawn(&a,&b);
}

int main(void){
    CBLogicalState *phone=&sinks[1];
    cb_logical_reset(&sinks[0]);cb_logical_reset(phone);

    /* A. Trim knob during a five-fragment waveform (PEAKS) transfer. */
    cb_page=CB_DRUM;cb_editor_cap=1;cb_editor_frames=32000;cb_editor_rate=1000;
    cb_trim_in=0;cb_trim_out=CB_MARK_MAX;
    for(unsigned i=0;i<CB_PEAK_BINS*2;i++)cb_drum_peaks[i]=(uint8_t)(i%2?90+i%30:10+i%20);
    settle();
    unsigned trim_steps=0,trim_packets=0,peaks_steps=0;
    for(unsigned k=0;k<6;k++){
        cb_view_revision++;
        unsigned transfer=0;
        for(unsigned i=0;i<k;i++){step_room(ROOM);transfer++;}
        cb_trim_in=1000+500*k;
        const unsigned want=pl_ms(cb_trim_in);
        unsigned steps=0;used_packets=0;
        while(phone->k1_number!=want && steps<64){step_room(ROOM);steps++;transfer++;}
        if(steps>trim_steps){trim_steps=steps;trim_packets=used_packets;}
        while(phone->peaks_known<CB_PEAK_BINS && transfer<64){step_room(ROOM);transfer++;}
        if(transfer>peaks_steps)peaks_steps=transfer;
        assert(phone->peaks_known==CB_PEAK_BINS);
        assert(matches_full_snapshot());
    }

    /* B. Scan during a dense 140-note bar (20 PHRASE fragments). */
    cb_page=CB_ROLL;cb_editor_cap=0;cb_live_state=4;cb_slot_kind=2;cb_slot_number=3;
    cb_poly_ready=1;cb_segment_count=140;
    for(unsigned i=0;i<140;i++)cb_segments[i]=(struct roll_segment){40+i%40,i%96,1,1};
    cb_scan=10;phone_revision++;settle();
    assert(phone->note_count==140 && phone->scan==10);
    /* Padding alone must compare equal; a visible one-tick gate edit must not. */
    CBLogicalState before=drawn(phone),altered=before;
    for(size_t i=offsetof(CBNote,flags)+sizeof altered.notes[21].flags;i<sizeof(CBNote);i++)
        ((unsigned char *)&altered.notes[21])[i]^=0xff;
    assert(same_drawn(&before,&altered));
    altered.notes[21].length++;
    assert(!same_drawn(&before,&altered));
    unsigned scan_steps=0,scan_packets=0;
    for(unsigned k=0;k<20;k+=3){
        for(unsigned i=0;i<140;i++)cb_segments[i].pitch=41+(i+k)%40;
        phone_revision++;
        for(unsigned i=0;i<k;i++)step_room(ROOM);
        cb_scan=20+k;
        unsigned steps=0;used_packets=0;
        while(phone->scan!=cb_scan && steps<64){step_room(ROOM);steps++;}
        if(steps>scan_steps){scan_steps=steps;scan_packets=used_packets;}
        settle();
        assert(phone->note_count==140 && matches_full_snapshot());
    }

    /* C. A sweep: Scan changes on every step while the bar streams. The control
       may not starve the bar, and every value must arrive within a bound. */
    for(unsigned i=0;i<140;i++)cb_segments[i].pitch=50+i%30;
    phone_revision++;
    unsigned sweep_steps=0,sweep_worst=0,since=0,phrase_done=0;
    for(;sweep_steps<200;sweep_steps++){
        cb_scan=(cb_scan+1)%128;
        step_room(ROOM);
        since=phone->scan==cb_scan?0:since+1;
        if(since>sweep_worst)sweep_worst=since;
        if(!phrase_done && phone->note_count==140 && phone->notes[139].pitch==50+139%30)phrase_done=sweep_steps+1;
        if(phrase_done && sweep_steps>=phrase_done+4)break;
    }
    settle();
    assert(matches_full_snapshot());

    /* D. A whole pad tap while the link is full. */
    cb_page=CB_KIT;cb_kit_hit=0;cb_kit_held=0;settle();
    cb_kit_hit=3;cb_kit_held=1u<<3;step_room(0);
    cb_kit_held=0;step_room(0);
    unsigned saw_press=0,saw_release=0;
    for(unsigned i=0;i<6;i++){
        step_room(ROOM);
        if(phone->kit_held==1u<<3 && phone->kit_hit==3)saw_press=1;
        if(saw_press && !phone->kit_held)saw_release=1;
    }
    /* A pad that stays held is shown held until it is released. */
    cb_kit_held=1u<<5;step_room(0);step_room(ROOM);assert(phone->kit_held==1u<<5);
    step_room(ROOM);assert(phone->kit_held==1u<<5);
    cb_kit_held=0;step_room(ROOM);assert(phone->kit_held==0);
    settle();assert(matches_full_snapshot());

    /* E. Short button feedback (VIEW zoom and CURSOR) during PEAKS + TITLE transfer. */
    cb_page=CB_DRUM;cb_editor_cap=1;cb_view_lo=0;cb_view_hi=CB_MARK_MAX;
    snprintf(cb_drum_title,sizeof cb_drum_title,"Long_Sample_Name_For_Priority_Check_0123456789_ABCDEFGHIJKLMN");
    cb_drum_revision++;settle();
    unsigned cursor_steps=0,view_steps=0;
    for(unsigned k=1;k<=3;k++){
        cb_drum_revision++;
        for(unsigned i=0;i<k;i++)step_room(ROOM);
        cb_editor_cursor=1500+k*250;
        cb_view_lo=1000*k;cb_view_hi=CB_MARK_MAX-1000*k;cb_view_revision++;
        unsigned steps=0;
        while((phone->cursor!=cb_editor_cursor || phone->view_in!=cb_view_lo || phone->view_out!=cb_view_hi) && steps<64){
            step_room(ROOM);steps++;
        }
        if(steps>cursor_steps)cursor_steps=steps;
        if(steps>view_steps)view_steps=steps;
        assert(phone->peaks_known<CB_PEAK_BINS); /* arrived ahead of remaining PEAKS */
        settle();
        assert(phone->peaks_known==CB_PEAK_BINS);
        assert(matches_full_snapshot());
    }

    printf("Room %u packets/step. Worst knob latency: Trim during peaks %u steps (%u packets), "
           "Scan during phrase %u steps (%u packets), Scan sweep %u steps behind with the bar done after %s%u steps. "
           "Peaks done within %u steps. Tap while blocked: press %s, release %s. View/Cursor during peaks+title: %u/%u steps.\n",
           ROOM,trim_steps,trim_packets,scan_steps,scan_packets,sweep_worst,phrase_done?"":"never, ",
           phrase_done?phrase_done:sweep_steps,peaks_steps,saw_press?"shown":"lost",saw_release?"shown":"lost",
           view_steps,cursor_steps);
#ifndef PL_REPORT_ONLY
    assert(trim_steps<=1 && scan_steps<=1);  /* control first: the next step with room */
    assert(view_steps<=1 && cursor_steps<=1);
    assert(sweep_worst<=1 && phrase_done && phrase_done<=2*20+2); /* fair share for the bar */
    assert(saw_press && saw_release);
#endif
    return 0;
}
