/* SPDX-License-Identifier: MPL-2.0
 * Buddy Play preset names, in tools/play_presets.py ALIASES order. A pack staged
 * by tools/stage_buddy_play.py names each take NN_<name>.wav. Generated; keep in
 * step with ALIASES (tests/firmware/test_native_blunt.py checks it).
 */
#define BP_NAMES 81u
static const char *const bp_names[BP_NAMES]={
    "Switchyard", "Plastic Meadow", "Night Perch", "Tin Rocket", "Red Lamp", "Mercury Coil",
    "Snapback", "Snowline", "Stiletto", "Gander", "Chiselled", "Crumb", "Downshaft",
    "Grindstone", "Knuckle", "Electric Current", "Ember Bass", "Gilt", "Night Rider",
    "Heavy Weather", "Heel Tap", "Notchline", "Cold Cut", "Low Ceiling", "Grass Court",
    "True North", "Nora", "Blunt", "Foam Glass", "Oxide Horn", "Fluted Tape", "Ribbon Strings",
    "Copper Coil", "Soft Landing", "Drift Hold", "Stance", "Tube Brass", "Beacon", "Crest",
    "Silver Thread", "Satin", "Keepsake", "Shortwave", "Crosswind", "Spore", "Bent Bell",
    "Leaf Keys", "Home Keys", "Quicksilver", "Ripple Keys", "Double Tap", "Promenade",
    "Soft Paws", "Worn Keys", "Footprints", "Clear Road", "Outline", "Pinlights", "Velvet Keys",
    "Greenhouse", "Fallow", "Apparition", "Canopy", "Bleepbox", "Windbreaker", "Bottle Pop",
    "Orbital Mouse", "Slipstream", "Wide Arc", "Fray", "Whistler", "Crushed Bits",
    "Crossbreeze", "Dry Strike", "Slate", "Canvas", "Spool", "Red Cap", "Needle Dust",
    "Odd Measure", "Frostlight"
};
/* How each preset plays on the Rhythm (tools/play_presets.py VOICING, from Play's
 * own data): BP_LOOP loops a sustaining take (Playback Mode Loop), BP_MONO plays one
 * voice however many tracks are chosen. Kits have neither. */
#define BP_LOOP 1u
#define BP_MONO 2u
static const uint8_t bp_flags[BP_NAMES]={
    0,3,1,3,3,1,2,1,0,0,3,0,2,1,1,1,0,3,3,3,3,3,0,2,0,1,1,
    1,1,0,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,0,0,1,1,1,1,
    0,1,0,0,1,3,0,1,1,1,1,3,3,1,1,1,1,0,0,0,0,0,0,0,0,0,0,
};
