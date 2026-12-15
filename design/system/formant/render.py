"""Render the interactive preview assets with the FM-1 native simulator (Linux/WSL + Pillow)."""
from pathlib import Path
import shutil
import json
import re
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "web/formant-preview-assets"


def main():
    WEB.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        app = tmp / "firmware"
        shutil.copytree(ROOT / "firmware", app, ignore=shutil.ignore_patterns("build", "web"))
        source = app / "app.c"
        source.write_text('#define app_frame production_frame\n#define app_input_only production_input_only\n' + source.read_text() + """
#undef app_frame
#undef app_input_only
void app_input_only(void){}
void app_frame(void){
    static int first=1, preset=0, morph=0, attack=64;
    int a=plat_enc(EN_SELECT), b=plat_enc(EN_K1), c=plat_enc(EN_K2);
    preset=cb_bound(preset+a,15);morph=cb_bound(morph+b,127);attack=cb_bound(attack+c,127);
    formant_preset=preset;formant_morph=morph;formant_attack=attack;formant_saved=0;cb_knob_page=0;
    if(first || a || b || c){
        panel_formant(first);
        /* The preview keeps Vowel and Attack side by side; on the device Attack is on page 2. */
        char v[8];cb_number(attack,v);panel_control(1,"K2 Attack",v,attack,P_LILAC);
    }
    /* The browser composes each preset from the shared neutral atlas. */
    if(first || b || a)formant_stage(127,morph,-1);
    first=0;
}
""")
        subprocess.run([sys.executable, str(ROOT / "platform/fm1-base/tools/build.py"), str(app), "--host"], check=True)
        host = app / "build/host/circuitbuddy_host"
        script = ["wait 100", "shot start.png"]
        # Every encoder step is followed by a refresh. Capture the real LCD strips
        # rather than approximating the font, shading or knob values in a browser.
        for series, knob, count in [("morph","K1",128), ("preset","SELECT",16), ("attack","K2",128)]:
            if series == "attack":
                script += ["spin K2 -64", "wait 50"]
            for value in range(count):
                if value:
                    script += [f"spin {knob} 1", "wait 50"]
                script += [f"shot {series}{value}.png"]
        (tmp / "scene.txt").write_text("\n".join(script)+"\n")
        subprocess.run([str(host), str(tmp / "scene.txt"), str(tmp)], cwd=tmp, check=True, stdout=subprocess.DEVNULL)

        def frame(name):
            with Image.open(tmp / (name + ".png")) as im:
                return im.convert("RGB")

        base = frame("start")
        assert base.size == (240,240)
        base.save(WEB / "screen.png")
        crops = [("morph", (8,50,232,152), 128, "stage"), ("morph",(8,156,120,201),128,"vowel"),
                 ("preset",(0,19,240,50),16,"title"), ("attack",(120,156,240,201),128,"attack")]
        for series, box, count, name in crops:
            w, h = box[2]-box[0], box[3]-box[1]
            atlas = Image.new("RGB", (16*w, (count//16)*h))
            unique = set()
            for i in range(count):
                tile = frame(f"{series}{i}").crop(box)
                unique.add(tile.tobytes())
                atlas.paste(tile, ((i%16)*w, (i//16)*h))
            assert len(unique) == count, (series, name, len(unique))
            atlas.save(WEB / (name + ".png"), optimize=True)
        # Sweep must leave the header, title, attack control and footer intact.
        for box in [(0,0,240,50),(120,156,240,201),(0,201,240,240)]:
            assert base.crop(box).tobytes() == frame("morph127").crop(box).tobytes()
        # The asset source explicitly holds the neutral stage to reuse it.
        assert frame("preset0").crop(crops[0][1]).tobytes() == frame("preset15").crop(crops[0][1]).tobytes()
        names = (app / "formant-panel.h").read_text().split("formant_presets[] = {",1)[1].split("};",1)[0]
        presets = re.findall(r'"([^"]+)"', names)
        assert len(presets) == 16
        (WEB / "presets.json").write_text(json.dumps(presets)+"\n")
        art = (app / "formant-panel.h").read_text().split("formant_art[16][3] = {",1)[1].split("};",1)[0]
        styles = [list(map(int, row)) for row in re.findall(r'\{(\d+),(\d+),(\d+)\}', art)]
        assert len(styles) == 16
        src = (app / "formant-panel.h").read_text().split("formant_sprites[16][10][12] = {",1)[1].split("};",1)[0]
        rows = re.findall(r'"([.#o+M]{11})"', src)
        assert len(rows) == 160
        sprites = [rows[i:i+10] for i in range(0, 160, 10)]
        src = (app / "formant-panel.h").read_text().split("formant_cast[16][3] = {",1)[1].split("};",1)[0]
        cast = [list(map(int, row)) for row in re.findall(r'\{(\d+),(\d+),(\d+)\}', src)]
        assert sorted(row[0] for row in cast) == list(range(16))
        (WEB / "styles.json").write_text(json.dumps({"styles":styles, "sprites":sprites, "cast":cast})+"\n")


if __name__ == "__main__":
    main()
