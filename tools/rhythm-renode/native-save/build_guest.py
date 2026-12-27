"""Build an isolated Arrhythmia ABI3 experiment for Renode. No installer or device I/O."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASE = 0x08010000
STOCK_SHA = "d5b9ff5dadf2e284f80d69ecb7087486cf0df315a697bed8272af9de0e90df15"
PROFILE = "devkit-abi3"
SITES = {
    "hook_save_write": (0x0802E036, 0x080220FC),
    "hook_save_sync": (0x0802E0A4, 0x080222BC),
}


def edit(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"unexpected upstream source at {before!r}")
    return source.replace(before, after)


def instrument(root):
    src = root / "patches/src"
    path = src / "devkit_abi3.c"
    if sha256(path.read_bytes()).hexdigest() != "e28ed730b01afc9d3b4f922f4634a1ab62d7c5662a6d5bac53a819349d1a3aec":
        raise ValueError("expected Arrhythmia devkit_abi3.c from 9f4a5e2")
    text = path.read_text()
    # Reserve the added state from the same heap as the existing devkit state.
    text = edit(text, "REGION_SIZE     0x200u", "REGION_SIZE     0x260u")
    text = edit(text, "struct state {", """struct state {
    volatile uint32_t stock_save[8];
    uint32_t ns_tx, ns_at;
    uint8_t ns_pack, ns_slot;
    volatile uint8_t ns_phase;""")
    text = edit(text, "void hook_sysex(", """static void ns_request(struct state *, const uint8_t *, uint32_t);
void hook_sysex(""")
    text = edit(text, "    if (cmd == 0x7F) {", """    if (cmd == 0x13) {
        ns_request(s, m, len);
        return;
    }
    if (cmd == 0x7F) {""")
    text = edit(text, "void hook_main(uint32_t timers)", """#include "transaction.h"
void hook_main(uint32_t timers)""")
    text = edit(text, "    clock_poll(s);", "    clock_poll(s);\n    ns_main(s);")
    path.write_text(text)
    for name in ("stock_save.h", "transaction.h"):
        shutil.copyfile(HERE / name, src / name)
    builder = root / "tools/build_lightshow.py"
    if sha256(builder.read_bytes()).hexdigest() != "1c7578279aeb804a7d3e05c027005553364c098b9cabed27a990b1a3690a3c62":
        raise ValueError("expected Arrhythmia build_lightshow.py from 9f4a5e2")
    setup = f"""
for hook, (site, target) in {SITES!r}.items():
    SITES[hook] = site
    STOCK_BL[site] = target
    TARGETS[{PROFILE!r}]["hooks"].append(hook)
"""
    builder.write_text(edit(builder.read_text(), 'if __name__ == "__main__":',
                            setup + '\nif __name__ == "__main__":'))


def assemble(stock, spec):
    if sha256(stock).hexdigest() != STOCK_SHA or spec["base_sha256"] != STOCK_SHA:
        raise ValueError("expected unpacked Circuit Rhythm 5706")
    image = bytearray(stock)
    spans = []
    for patch in spec["patches"]:
        start = int(patch["addr"], 16) - BASE
        old, new = bytes.fromhex(patch["expect"]), bytes.fromhex(patch["new"])
        end = start + len(old)
        if not old or len(new) != len(old) or start < 0x1c8 or end > 0x70000:
            raise ValueError("invalid guest patch bounds")
        if any(start < b and end > a for a, b in spans):
            raise ValueError("overlapping guest patches")
        spans.append((start, end))
        if end > len(image):
            image.extend(b"\xff" * (end - len(image)))
        if image[start:end] != old:
            raise ValueError(f"unexpected bytes at {patch['addr']}")
        image[start:end] = new
    return image


def build(sdk, stock, out):
    data = stock.read_bytes()
    if sha256(data).hexdigest() != STOCK_SHA:
        raise ValueError("expected unpacked Circuit Rhythm 5706")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("tools", "patches", "modules"):
            shutil.copytree(sdk / name, root / name)
        (root / "build").mkdir()
        (root / "build/circuit-rhythm-5706.bin").write_bytes(data)
        instrument(root)
        subprocess.run([sys.executable, "-I", "tools/build_lightshow.py", PROFILE], cwd=root, check=True)
        spec = json.loads((root / "patches" / (PROFILE + ".json")).read_text())
        image = assemble(data, spec)
        with out.open("xb") as f:
            f.write(image)
        print("Renode only", sha256(image).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("stock", type=Path)
    parser.add_argument("out", type=Path)
    build(**vars(parser.parse_args()))
