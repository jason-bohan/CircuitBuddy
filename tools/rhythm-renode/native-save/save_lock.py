"""Compare private 5706 guest PROBE replies with and without Shift+Save at boot."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from exercise import PanelRhythmBridge, build_card, check, file_hash
from preserve import expect

MODEL = Path(__file__).resolve().parents[1]

# Runs in Renode's IronPython. Read the same selected observer buffers as the
# stock admission branch at 0804ed7a, without writing guest RAM.
OBSERVE = '''    def observe(ptr, i):
        obj = word(ptr)
        buf = word(obj + 12 + 4 * ((word(obj + 4) >> i) & 1))
        return word(buf + 4 * i)
    ctrl = word(word(0x20006e94))
    save = word(ctrl + 0x48)
    if word(ctrl) != 0x080672e4 or word(save) != 0x08067b94:
        raise ValueError("unexpected UI controller")
    return {"flags": observe(save + 0x24, 0), "project": observe(save + 0x18, 2),
            "armed": observe(save + 12, 0) & 255, "shift": observe(save + 0x1c, 0) & 255,
            "ok": True, "pack":'''


def instrument(root, held):
    # Hold the two SPI4 switches before the first scan, then release both.
    # Only the boot gesture differs. No panel tap or SAVE request follows.
    server = root / "renode_usb_server.py"
    fixture = root / "native_save_fixture.py"
    boot = "        server.tick(boot_ms)"
    start = '    return {"ok": True, "pack":'
    for path, old, new in (
        (server, boot, f'''        keys = machine["sysbus.spi4.panelKeys"]
        if {held}:
            keys.Press(0, 1)
            keys.Press(21, 2)
        server.tick(boot_ms)
        keys.ReleaseAll()
        server.tick(400)'''),
        (fixture, start, OBSERVE),
    ):
        source = (MODEL / path.name).read_text()
        check(source.count(old) == 1, f"unexpected fixture {path.name}")
        path.write_text(source.replace(old, new))
    return server


def run(stage, image, renode):
    with TemporaryDirectory(prefix="cb-save-lock-") as tmp:
        root = Path(tmp)
        local = root / "guest"
        shutil.copytree(stage, local)
        shutil.copyfile(image, local / "rhythm.bin")
        seed = build_card(root / "seed.img")
        baseline = file_hash(seed)
        print("guest", file_hash(image), "seed", baseline, flush=True)
        samples = []
        for held in (False, True):
            server = instrument(root, held)
            with PanelRhythmBridge(sd_image=seed, stage_dir=local, server_script=server,
                                   renode_bin=renode, itcm=True, startup_timeout=600) as guest:
                state = guest.request({"cmd": "save_fixture_state"})
                print(f"Shift+Save={held} flags={state['flags']:08x} project={state['project']:08x}",
                      flush=True)
                check((state["pack"], state["slot"], state["running"], state["armed"], state["shift"])
                      == (2, 0, 0, 0, 0), "unexpected project, transport or button state")
                expect(guest, 1, 0, 2 if held else None)
                samples.append(state)
            check(file_hash(seed) == baseline, "seed changed")
        normal, locked = samples
        check(normal["flags"] == locked["flags"] and normal["flags"] & 8,
              "stock permission changed")
        check(not normal["project"] & 1 and locked["project"] == normal["project"] + 1,
              "expected only the stock Save Lock bit to change")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("renode")
    run(**vars(parser.parse_args()))
