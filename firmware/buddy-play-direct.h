/* SPDX-License-Identifier: MPL-2.0
 * Each explicitly selected native Rhythm sample track owns one held FM-1 key.
 * PRESETS finds every Buddy Play WAV in the loaded pack, then steps through them.
 * Snapshot its channel and pitch so release is independent of octave/settings.
 * The page's knobs, slides and pads live in buddy-play-knobs.h.
 */
#include "buddy-play-knobs.h"
static struct { uint8_t key,pitch,note,channel; } bp_voice[8]; /* key is one-based; note is what the track was sent */
static uint8_t bp_mode_owned;  /* selected tracks whose Gated/Loop mode we explicitly set */
static uint8_t bp_track_slot[8];   /* the sample each chosen track was last sent (CC 8) */
static unsigned bp_mask;
static uint8_t bp_voice_age[8]={0,1,2,3,4,5,6,7};   /* oldest first; no timestamp wrap */
/* Keys as one keyboard: bit u < 25 is the Rhythm pad keyboard's semitone u, two octaves
   below the FM-1; bit 24 + k is FM-1 key k (the pads' top C is the FM-1's lowest). */
static uint64_t bp_previous,bp_pending;
#define BP_KEY(u) ((uint64_t)1<<(u))
static int bp_live(void){
    return direct.connected && direct.bp_mask && plat_ms()-direct.bp_last<1500u;
}
/* Validate the complete selected voice set against the latest settings.
   An asynchronous recall footer may make a preset ready after a remap. */
static const char *bp_route_error(void){
    if(!direct.bp_mask)return "Choose Rhythm tracks";
    if(!direct.connected || !direct.have_pack)return "Check track MIDI channel";
    for(unsigned lane=0;lane<8;lane++)if(direct.bp_mask&(1u<<lane)){
        unsigned ch=direct.channels[lane];
        if(ch>=15)return "Check track MIDI channel";
        for(unsigned i=0;i<8;i++)if(i!=lane && direct.channels[i]==ch)return "Channel shared by tracks";
    }
    return 0;
}
static int bp_knob_turn(unsigned k,int delta){
    if(direct.bp_ready!=2 || !bp_live() || direct.bp_mask!=bp_mask || direct.job>=DR_KNOB_READ ||
       !bp_adjust_knob(direct.bp_choice,k,delta))return 0;
    if(k==BPK_VOICES){direct.bp_prepared=0;direct.bp_ready=1;}
    return 1;
}

static unsigned bp_count(unsigned bits){
    unsigned count=0;
    while(bits){bits&=bits-1;count++;}
    return count;
}
static unsigned bp_tails(void){
    unsigned n=0;
    for(unsigned i=0;i<8;i++)n+=bp_env[i].phase==BPV_TAIL;
    return n;
}
/* Keys sounding: a wide preset's right track doubles its left track's key. */
static unsigned bp_sounding(void){
    unsigned count=0;
    for(unsigned i=0;i<8;i++)count+=bp_voice[i].key && !(bp_wide_right&(1u<<i));
    return count;
}
static void bp_send(unsigned cin,unsigned channel,unsigned key,unsigned value){
    plat_midi_send(cin | ((cin*16u+channel)<<8) | (key<<16) | (value<<24),TO_USB);
}
/* Note-off precedes restoring the Rhythm mixer trim. A replacement attack
   consumes BPV_RESTORE without a full-volume CC between old and new notes.
   Only explicitly gated/looped tracks can safely restore on note-off: an
   unknown single-track playback mode might still be sounding a one-shot.
   If the project/pack or channel context was retired, never write old trim
   into the new project. Note-off on the old channel remains the panic path. */
static int bp_finish_level(unsigned i){
    if(bp_env[i].phase!=BPV_RESTORE)return 1;
    if((bp_mode_owned&(1u<<i)) && bp_live() && direct.bp_ready==2 && direct.bp_mask==bp_mask &&
       direct.channels[i]==bp_voice[i].channel){
        if(direct.job!=DR_IDLE || direct.quiet)return 0;
        unsigned out=bp_knob[BPK_OUTPUT];
        if(bp_cc_sent[i][4]!=out){
            if(!plat_midi_out_room(TO_USB))return 0;
            bp_send(11,bp_voice[i].channel,29,out);
            bp_cc_sent[i][4]=(uint8_t)out;
        }
    }
    bp_env[i].phase=BPV_IDLE;
    return 1;
}
/* soft: a key-up starts the voice's Release tail instead of its note-off. */
static int bp_release_mode(uint64_t keep,int soft){
    uint32_t now=plat_ms();
    for(unsigned i=0;i<8;i++){
        unsigned key=bp_voice[i].key,tail=bp_env[i].phase==BPV_TAIL;
        if(key ? !!(keep&BP_KEY(key-1)) : !tail)continue;
        if(soft && (!key || bp_env_tail(i,now))){
            if(key){bp_voice[i].key=0;cb_dirty=1;}
            continue;
        }
        if(direct.connected){
            if(!plat_midi_out_room(TO_USB))return 0;
            bp_send(8,bp_voice[i].channel,bp_voice[i].note,0);
        }
        bp_voice[i].key=0;bp_env[i].phase=BPV_RESTORE;cb_dirty=1;
    }
    return 1;
}
static int bp_release(uint64_t keep){
    if(!bp_release_mode(keep,0))return 0;
    for(unsigned i=0;i<8;i++)if(!bp_finish_level(i))return 0;
    return 1;
}
/* The chosen preset's flags from buddy-play-names.h (loop, mono). */
static unsigned bp_preset_flags(void){
    if(direct.bp_choice>=BP_NAMES)return 0;
    unsigned f=bp_flags[direct.bp_choice],m=bp_voice_choice();
    return m==BPV_POLY?f&~BP_MONO:m==BPV_MONO?f|BP_MONO:f;
}
/* The chosen preset's take for a zone and side (direct-rhythm.h bp_takes), or 255. */
static unsigned bp_take(unsigned zone,unsigned side){
    unsigned slot=direct.bp_choice<BP_NAMES?bp_takes[direct.bp_choice][zone][side]:255;
    return slot<128?slot:255;
}
/* A wide preset's right side, staged as NN_<name> R.wav next to its left side (#637). */
static unsigned bp_right_slot(void){return bp_take(1,1);}
/* The take a track plays for a pitch (#635): the zone whose root is nearest, the higher one
 * on a tie, among those staged for this side; middle C when it has no other. Returns the
 * slot and sets *note to what the track is sent so the take sounds at that pitch. */
static unsigned bp_zone_take(unsigned pitch,unsigned side,unsigned *note){
    unsigned zone=1,dist=255;
    for(unsigned z=0;z<BP_ZONES;z++){
        if(bp_take(z,side)==255)continue;
        unsigned d=pitch>bp_roots[z]?pitch-bp_roots[z]:bp_roots[z]-pitch;
        if(d<=dist){zone=z;dist=d;}
    }
    int n=(int)pitch+60-(int)bp_roots[zone];
    *note=(unsigned)(n<0?0:n>127?127:n);
    unsigned slot=bp_take(zone,side);
    return slot<128?slot:side?bp_right_slot():direct.bp_slot;
}
/* #639: the take a key plays instead of middle C's own, or 255. A soft key (velocity under
 * BP_SOFT_BELOW) plays the soft layer; other keys alternate middle C and the second round
 * robin. Only a mono preset's keys nearest middle C, as staged. Called once per key, so a
 * pair of tracks never splits the turn. */
#define BP_SOFT_BELOW 64u
static unsigned bp_layer_take(unsigned pitch,unsigned vel){
    if(direct.bp_choice>=BP_NAMES || bp_right_slot()!=255)return 255;
    unsigned note,slot=bp_zone_take(pitch,0,&note);
    if(slot!=direct.bp_slot && slot!=bp_take(1,0))return 255;     /* a low or high C take */
    const uint8_t *layer=bp_layers[direct.bp_choice];
    if(vel && vel<BP_SOFT_BELOW && layer[0]<128)return layer[0];
    if(layer[1]>=128)return 255;
    bp_rr_turn^=1;
    return bp_rr_turn?layer[1]:255;
}
/* The tracks a key starts: a mono preset plays one voice, on the first chosen track.
 * A wide preset (one with a right take) keeps one voice per chosen track: the tracks take
 * its left and right takes in turn, panned left and right (bp_alt_*). With Stereo Pairs on,
 * or for a mono wide preset, it pairs the chosen tracks in order instead: the first of each
 * pair plays the left take hard left, the next the right take hard right, so each key is in
 * stereo but there are half the voices (an odd last track rests). One chosen track plays
 * the left take alone. Updates the masks bp_targets pans by. */
static unsigned bp_voices(void){
    unsigned lefts=bp_mask,rights=0,alt=0,mono=bp_preset_flags()&BP_MONO;
    unsigned wide=bp_right_slot()<128 && bp_count(bp_mask)>1;
    if(wide && !mono && !bp_knob[BPK_PAIRS]){
        /* Stereo Pairs off: every chosen track is a voice, sides alternating. */
        for(unsigned i=0,odd=0;i<8;i++)if(bp_mask&(1u<<i)){if(odd)alt|=1u<<i;odd^=1;}
    }else if(wide){
        lefts=0;
        for(unsigned i=0,odd=0;i<8;i++)if(bp_mask&(1u<<i)){*(odd?&rights:&lefts)|=1u<<i;odd^=1;}
        if(bp_count(lefts)>bp_count(rights))lefts&=~(1u<<(31-__builtin_clz(lefts)));
    }
    if(mono){lefts&=-lefts;rights&=-rights;}
    bp_wide_left=(uint8_t)(rights?lefts:0);bp_wide_right=(uint8_t)rights;
    bp_alt_right=(uint8_t)alt;bp_alt_left=(uint8_t)(alt?lefts&~alt:0);
    bp_spread=!rights && !alt && !!(lefts&(lefts-1));
    return lefts;
}
/* The right track that doubles a wide preset's left track i, or 8. */
static unsigned bp_partner(unsigned i){
    unsigned above=bp_wide_right&~((2u<<i)-1u);
    return bp_wide_left&(1u<<i) && above?(unsigned)__builtin_ctz(above):8u;
}
/* Only the lead track is an allocator lane; its stereo partner follows it. */
static unsigned bp_pick_voice(unsigned available){
    unsigned tail=8,held=8;
    for(unsigned i=0;i<8;i++){
        unsigned lane=bp_voice_age[i];
        if(!(available&(1u<<lane)))continue;
        if(bp_voice[lane].key){if(held==8)held=lane;}
        else if(bp_env[lane].phase==BPV_TAIL){if(tail==8)tail=lane;}
    }
    /* Keep the previous lowest-free-track routing when no note needs stealing. */
    for(unsigned i=0;i<8;i++)
        if((available&(1u<<i)) && !bp_voice[i].key && bp_env[i].phase!=BPV_TAIL)return i;
    return tail<8?tail:held;
}
static void bp_promote_voice(unsigned lane){
    unsigned i=0;
    while(bp_voice_age[i]!=lane)i++;
    for(;i<7;i++)bp_voice_age[i]=bp_voice_age[i+1];
    bp_voice_age[7]=(uint8_t)lane;
}
static uint8_t bp_looped;   /* tracks this page set to Loop, to put back on a non-looping preset */
static int bp_prepare(int poly){
    unsigned loop=!!(bp_preset_flags()&BP_LOOP);
    bp_loop_attack=loop;
    for(unsigned i=0;i<8;i++){
        unsigned bit=1u<<i;
        if(!(bp_mask&bit) || (direct.bp_prepared&bit))continue;
        if(plat_midi_out_room(TO_USB)<4u)return 0;
        unsigned ch=direct.channels[i];
        bp_track_slot[i]=(uint8_t)((bp_wide_right|bp_alt_right)&bit?bp_right_slot():direct.bp_slot);
        bp_send(11,ch,8,bp_track_slot[i]);
        /* A sustaining preset loops its take until note-off; the rest play it once, gated. */
        bp_mode_owned&=(uint8_t)~bit;
        if(poly || loop || (bp_looped&bit)){
            bp_send(11,ch,12,loop?2:1);
            bp_mode_owned|=(uint8_t)bit;
        }
        bp_looped=(uint8_t)(loop?bp_looped|bit:bp_looped&~bit);
        if(poly){
            bp_send(11,ch,15,0); /* Independent tails, no choke */
            bp_send(11,ch,16,0); /* Chromatic keyboard */
        }
        direct.bp_prepared|=bit;
        memset(bp_cc_sent[i],255,sizeof bp_cc_sent[i]);
    }
    return 1;
}
/* Send each selected track what the knobs and its envelope want now. */
static void bp_stream(void){
    uint32_t now=plat_ms();
    if(now-bp_tick_ms<5u)return;
    bp_tick_ms=now;
    static uint32_t drawn;   /* the LED field drifts while a voice sounds */
    if(cb_page==CB_BUDDY_PLAY && bp_sounding() && now-drawn>=80u){drawn=now;cb_dirty=1;}
    for(unsigned i=0,voice=0;i<8;i++){
        if(!(bp_mask&(1u<<i)))continue;
        if(!bp_finish_level(i))return;
        uint8_t v[8];unsigned level;
        bp_targets(i,voice++,now,v,&level);
        int done;
        bp_env_gain(i,now,&done);
        if(bp_env[i].phase==BPV_TAIL && done){
            if(!plat_midi_out_room(TO_USB))return;
            bp_send(8,bp_voice[i].channel,bp_voice[i].note,0);
            bp_env[i].phase=BPV_RESTORE;
            if(!bp_finish_level(i))return;
            continue;
        }
        v[4]=(uint8_t)level;
        for(unsigned c=0;c<8;c++){
            if(c==4 && bp_env[i].phase==BPV_IDLE)continue;   /* unrelated idle tracks retain their own mixer trim */
            if(bp_cc_sent[i][c]==v[c])continue;
            if(!plat_midi_out_room(TO_USB))return;
            bp_send(11,direct.channels[i],bp_ccs[c],v[c]);bp_cc_sent[i][c]=v[c];
        }
    }
}
/* Step to the next preset found in this pack, wrapping. 0 if there is no other. */
static int bp_step(int delta){
    for(unsigned n=1;n<BP_NAMES;n++){
        unsigned k=(direct.bp_choice+(delta>0?n:BP_NAMES-n))%BP_NAMES;
        if(direct.bp_found[k]<128){direct.bp_choice=k;direct.bp_slot=direct.bp_found[k];return 1;}
    }
    return 0;
}
static const char *bp_name(void){
    return direct.bp_choice<BP_NAMES?bp_names[direct.bp_choice]:"Preset";
}
/* The hub's Buddy Play part (hub-parts.h HP_BUDDY) plays through the same voices as the keys:
   each sounding part note holds one more key in the shared keyboard, at the bit for its
   pitch in the current octave (folded by octaves into the keyboard if the octave moved since).
   bp_part_key remembers each pitch's bit so its release clears the bit it set. */
static uint64_t bp_part_keys,bp_part_fresh;
static uint8_t bp_part_vel[64],bp_part_key[128];   /* velocity per key bit; key bit + 1 per pitch */
static void bp_part_forget(void){bp_part_keys=bp_part_fresh=0;memset(bp_part_key,0,sizeof bp_part_key);}
static int bp_part_route(void){
    return bp_live() && direct.bp_ready==2 && direct.bp_mask==bp_mask && cb_page==CB_BUDDY_PLAY;
}
static void bp_part_note(unsigned pitch,unsigned velocity){
    pitch&=127u;
    if(velocity){
        int k=(int)pitch-5-12*(int)cb_octave;
        while(k<0)k+=12;
        while(k>50)k-=12;
        bp_part_key[pitch]=(uint8_t)(k+1);
        bp_part_keys|=BP_KEY(k);bp_part_fresh|=BP_KEY(k);   /* a repeat on a held key attacks again */
        bp_part_vel[k]=(uint8_t)(velocity>127?127:velocity);
        return;
    }
    if(!bp_part_key[pitch])return;
    unsigned k=bp_part_key[pitch]-1u;
    bp_part_key[pitch]=0;
    for(unsigned q=0;q<128;q++)if(bp_part_key[q]==k+1u)return;   /* another part pitch folded onto it */
    bp_part_keys&=~BP_KEY(k);bp_part_fresh&=~BP_KEY(k);
}
/* A key's velocity, as the attack below reads it: a pad's own, else the FM-1 key's. */
static unsigned bp_hand_velocity(unsigned k){
    return k<25 && (direct.bp_pads>>k&1)?direct.bp_pad_vel[k]:cb_velocity[k-24];
}
/* FM-1 REC on the Buddy Play page (hub-parts.h): the keys played by hand, never the part's own
   notes, go to the part. Bit u < 25 is the pads' semitone u (source HF_SRC_PAD + u), bit 24 + k
   FM-1 key k (HF_SRC_PANEL + k); the shared top C is one key. */
static void bp_record_keys(uint64_t hand,int playing){
    static uint64_t held;
    uint64_t changed=hand^held;
    held=hand;
    while(changed){
        unsigned k=(unsigned)__builtin_ctzll(changed);
        changed&=changed-1u;
        unsigned source=k>=24?HF_SRC_PANEL+(k-24u):HF_SRC_PAD+k,pitch=5+12*cb_octave+k;
        if(!(hand&BP_KEY(k))){hp_key(HP_BUDDY,pitch,0,source);continue;}
        if(!playing)continue;
        unsigned vel=bp_hand_velocity(k);
        hp_key(HP_BUDDY,pitch,vel?vel:96,source);
    }
}
static void bp_input(int preset,uint32_t fm1_keys,int visible){
    unsigned live=bp_live();
    if(!live){direct.bp_pads=0;direct.bp_pad_octave=0;}
    if(direct.bp_ready==1){
        const char *refusal=bp_route_error();
        if(refusal){
            direct.bp_ready=0;direct.bp_prepared=0;direct.bp_auto=3;
            direct_status(refusal);cb_dirty=1;
        }
    }
    /* Rhythm knobs 1-8 are the simulator's eight macros: Attack, Decay, Sustain, Release,
       Cutoff, Resonance, Filter Env, Bloom (the ring row on the Filter and Envelope pages);
       with Sample Rec held, 1-4 are Pitch and Mod slow and fast, 5-8 Wash, Echo, Fuzz and
       Swirl (buddy-play-knobs.h). */
    for(unsigned m=0;m<16;m++)if(direct.bp_turn[m]){
        int d=direct.bp_turn[m];
        if(live && cb_page==CB_BUDDY_PLAY){
            if(m<8)bp_knob_turn(m<4?BPK_ATTACK+m:m-4,d);
            else switch(m-8){
            case 0: bp_pitch_range=2;bp_knob_turn(BPK_PITCH,d);break;      /* slow bend */
            case 1: bp_mod_ms=667;bp_knob_turn(BPK_MOD,d);break;           /* slow tremolo */
            case 2: bp_pitch_range=12;bp_knob_turn(BPK_PITCH,d);break;     /* fast: octave */
            case 3: bp_mod_ms=111;bp_knob_turn(BPK_MOD,d);break;           /* fast tremolo */
            case 4: bp_knob_turn(BPK_RELEASE,d);bp_knob_turn(BPK_REVERB,d);break;   /* Wash */
            case 5: bp_knob_turn(BPK_DELAY,d);bp_knob_turn(BPK_REVERB,d/2);break;   /* Echo */
            case 6: bp_knob_turn(BPK_CASSETTE,d);bp_knob_turn(BPK_COMP,d);break;    /* Fuzz */
            default: bp_knob_turn(BPK_CHORUS,d);bp_knob_turn(BPK_SPINNER,d);         /* Swirl */
            }
            cb_dirty=1;
        }
        direct.bp_turn[m]=0;
    }
    if(direct.bp_out_turn){   /* Mixer held in 08blunt.mod on a Buddy Play track */
        if(live && bp_knob_turn(BPK_OUTPUT,direct.bp_out_turn))cb_dirty=1;
        direct.bp_out_turn=0;
    }
    if(direct.bp_pad_octave){
        cb_keyboard_octave((int)cb_octave+(direct.bp_pad_octave>0?1:-1));
        direct.bp_pad_octave=0;cb_dirty=1;
    }
    const uint64_t hand=((uint64_t)fm1_keys<<24)|direct.bp_pads;
    bp_record_keys(hand,live && visible && direct.bp_ready==2 && cb_page==CB_BUDDY_PLAY);
    uint64_t keys=hand|bp_part_keys;
    /* A part note on a key already held by hand joins it rather than attacking it again
       (the pass that records a key plays it on its step, while the key is still down). */
    uint64_t fresh=(keys & ~bp_previous)|(bp_part_fresh & keys & ~hand);
    bp_part_fresh=0;
    bp_previous=keys;
    if(!live || direct.bp_mask!=bp_mask || cb_page!=CB_BUDDY_PLAY){
        bp_pending=0;bp_part_forget();
        if(!bp_release(0))return;
        /* A long verified SD read can delay the selected-track heartbeat.
         * Do not lose the prepared route solely for that gap during our
         * explicit Knobs SAVE. No notes play until the genuine heartbeat
         * returns; a changed mask, project, link or view still retires it. */
        if(live || !direct.connected || !direct.known_project || !ks_saving() ||
           direct.bp_mask!=bp_mask || cb_page!=CB_BUDDY_PLAY){
            direct.bp_ready=0;
            if(direct.bp_auto==3)direct.bp_auto=0;
            bp_mask=live?direct.bp_mask:0;
        }
    }
    if(!visible || direct.bp_ready!=2){
        bp_pending=0;bp_part_forget();
        if(!bp_release(0))return;
    }
    /* Tracks just chosen in 08blunt.mod open the page and find the presets at once, as
       the first PRESETS turn does, so choosing tracks is enough to play. */
    unsigned find=!preset && direct.bp_auto && direct.bp_auto!=3;
    if(!live)direct.bp_auto=0;
    if((preset || find) && live && visible && direct.job==DR_IDLE && !direct.quiet && !ks_saving() &&
       !(direct.bp_auto==2 && (!direct.explicit_stop || lib_playing())) &&
       !(bp_ks.retry && !bp_ks.verify)){
        /* A deliberate PRESETS retry can ask for fresh routing, but a
           still-invalid reply must not erase the parked session. */
        if(direct.bp_auto!=3)direct.bp_auto=0;
        if(!bp_release(0))return;
        if(!find && direct.bp_ready==2 && cb_page==CB_BUDDY_PLAY && bp_step(preset)){
            /* Same pack and tracks: re-select the sample on each track. */
            direct.bp_prepared=0;direct.bp_ready=1;
            direct_status(bp_name());cb_dirty=1;
        }else{
            cb_enter(CB_BUDDY_PLAY);
            direct.bp_ready=0;
            direct_status("Finding presets in pack");
            direct_begin(DR_PLAY_SETTINGS);
        }
        fresh=0;
    }
    /* A knob file save or load holds the link: no notes or CCs between its SysEx. */
    if(direct.job>=DR_KNOB_READ || ks_saving()){bp_pending=0;return;}
    if(cb_page!=CB_BUDDY_PLAY || !visible)return;
    if(!live){
        if(direct.bp_shown){direct_status("Choose Rhythm tracks");direct.bp_shown=0;}
        return;
    }
    direct.bp_shown=1;
    if(direct.bp_ready==1)bp_load_knobs(direct.bp_choice);
    unsigned voices=bp_voices(),poly=voices&(voices-1);
    if(direct.bp_ready==1){
        if(!bp_prepare(poly || bp_wide_right))return;   /* a pair must not choke itself */
        direct.bp_ready=2;direct_status("Play FM-1 keys");cb_dirty=1;
    }
    if(direct.bp_ready!=2)return;
    uint64_t queued=bp_pending&keys;
    bp_pending=queued;
    if(poly){
        /* Only admit as many attacks from this scan as there are voices.
           Deferred attacks from an older scan do not use the new scan's limit. */
        uint64_t incoming=fresh;
        for(unsigned n=bp_count(voices);incoming && n;n--){
            uint64_t key=incoming & -incoming;
            bp_pending|=key;
            incoming^=key;
        }
    }else bp_pending|=fresh;
    uint64_t keep=keys;
    if(bp_knob[BPK_FREEZE]){
        /* Freeze: released keys keep sounding until a new chord starts on empty keys. */
        uint64_t held=0;
        for(unsigned i=0;i<8;i++)if(bp_voice[i].key)held|=BP_KEY(bp_voice[i].key-1);
        if(!(fresh && !(keys&~fresh)))keep|=held;
    }
    if(!bp_release_mode(!poly && bp_pending?0:keep,!(!poly && bp_pending)))return;
    while(bp_pending){
        unsigned i=bp_pick_voice(voices);
        if(i==8)break;
        unsigned twin=bp_partner(i);
        if(plat_midi_out_room(TO_USB)<(twin<8?8u:4u))return;
        uint64_t attacks=poly && queued?queued:bp_pending;
        unsigned k=0;
        while(!(attacks&BP_KEY(k)))k++;
        if(!poly)while((bp_pending>>k)>1)k++; /* existing mono high-key priority */
        unsigned pitch=5+12*cb_octave+k,ch;
        unsigned vel=hand&BP_KEY(k)?bp_hand_velocity(k):bp_part_vel[k];   /* else a part note */
        /* Both old sides stop before either replacement side starts. */
        for(unsigned t=i;t<8;t=t==i?twin:8)
            if(bp_voice[t].key || bp_env[t].phase==BPV_TAIL)
                bp_send(8,bp_voice[t].channel,bp_voice[t].note,0);
        uint32_t now=plat_ms();
        unsigned layer=bp_layer_take(pitch,vel);
        /* A wide preset's right track plays the same key with the same envelope. */
        for(unsigned t=i;t<8;t=t==i?twin:8){
            uint8_t v[8];unsigned level;ch=direct.channels[t];
            /* The nearest recorded pitch: a new take goes to the track before its note-on. */
            unsigned side=t!=i || (bp_alt_right>>t&1);
            unsigned note,slot=bp_zone_take(pitch,side,&note);
            if(layer<128 && !side)slot=layer;
            if(slot!=bp_track_slot[t]){bp_send(11,ch,8,slot);bp_track_slot[t]=(uint8_t)slot;}
            bp_env_start(t,now);bp_targets(t,0,now,v,&level);
            if(bp_cc_sent[t][4]!=level){bp_send(11,ch,29,level);bp_cc_sent[t][4]=(uint8_t)level;}
            bp_send(9,ch,note,vel?vel:96);
            bp_voice[t].key=k+1;bp_voice[t].pitch=pitch;bp_voice[t].note=note;bp_voice[t].channel=ch;
        }
        bp_promote_voice(i);
        queued &= ~BP_KEY(k);
        bp_pending &= ~BP_KEY(k);cb_dirty=1;
    }
    bp_pending=0;
    bp_stream();
}
