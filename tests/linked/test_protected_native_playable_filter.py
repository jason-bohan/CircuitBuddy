"""Opt-in protected native filename is not a playable sample; raw slots stay occupied."""
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import test_hub_drum_sample_picker as picker
from rhythm_card import wav
from test_managed_parts_intent import replace_file


def instrument_candidate_filter(folder):
    replace_file(folder, "hub-library.h", '    n-=4;\n    if(n==16 && (lib_ci(s,"CB Parts ",9)',
                 '''    n-=4;
    if(n==17 && lib_ci(s,"CB Native ",10)){
        if(!lib_digit(s[10]) || !lib_digit(s[11]) || s[12]!='-')return 0;
        unsigned project=(s[10]-'0')*10u+s[11]-'0',gen=0;
        for(i=13;i<17;i++){
            if(!lib_digit(s[i]))return 0;
            gen=gen*10u+s[i]-'0';
        }
        return project>=1 && project<=64 && gen>=1 && gen<=127;
    }
    if(n==16 && (lib_ci(s,"CB Parts ",9)''')


class ProtectedNativePlayableFilter(picker.HubDrumSamplePicker):
    @classmethod
    def setUpClass(cls):
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def reader(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                instrument_candidate_filter(Path(dst))
            return result

        with patch("shutil.copytree", side_effect=reader):
            super().setUpClass()

    def test_candidate_namespace_hidden_even_if_container_stripped(self):
        c = self.c
        # A legal silent re-encode with the reserved filename remains a
        # quarantined occupied PCM slot, not a playable sample.
        c.card.samples[3] = ("03_CB Native 06-0001.wav", wav([0]*2400, 48000))
        c.card.samples[4] = ("04_cb native 64-0127.wav", wav([0]*2400, 48000))
        # Similar but noncanonical filenames are not reserved.
        c.card.samples[5] = ("05_CB Native 00-0001.wav", wav([1]*2400, 48000))
        c.card.samples[6] = ("06_CB Native 06-0128.wav", wav([1]*2400, 48000))
        before = dict(c.card.samples)
        c.fm1_tap("SEL")
        c.pump(800)
        self.assertEqual(c.fm1_value("cb_page"), picker.CB_FILES)
        self.assertEqual(c.fm1_value("cb_rows"), 5)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(1500)
        self.assertEqual(self.writes(start), [[0xb0+self.ch, 8, 2]])
        self.assertEqual(c.fm1_value("direct_slot"), 2)
        self.assertTrue(c.card.samples == before)
        self.assertFalse(c.card.writes)


for _name in dir(picker.HubDrumSamplePicker):
    if _name.startswith("test_") and _name not in ProtectedNativePlayableFilter.__dict__:
        setattr(ProtectedNativePlayableFilter, _name, None)


if __name__ == "__main__":
    unittest.main()
