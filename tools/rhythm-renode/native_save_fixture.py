"""Renode-only observations for the pinned synthetic project in #1231."""
def project_state(machine, scratch_bytes=False):
    bus = machine.SystemBus

    def word(addr):
        if not (0x20000000 <= addr <= 0x2004fffc and addr % 4 == 0):
            raise ValueError("invalid project link")
        return int(bus.ReadDoubleWord(addr))

    # Same controller chain as Buddy Grid and transport chain as enginepack.c.
    p = word(word(word(word(0x20006eec)) + 0x38)) - 4
    if word(p) != 0x08066f64:
        raise ValueError("missing controller")
    store = word(p + 20)
    if word(store + 0x29484) != store:
        raise ValueError("missing store")
    if scratch_bytes:
        # Stock END restores exactly this prefix from DSP word address E80000.
        import System
        return {"ok": True, "scratch": System.Convert.ToBase64String(bus.ReadBytes(store, 0x25800))}
    t = word(0x20006ea4)
    for vt, offset in ((0x080672e4, 0x60), (0x08067cac, 12), (0x08069030, 4), (0x08066b80, 8)):
        if word(t) != vt:
            raise ValueError("invalid transport link")
        t = word(t + offset)
    if word(t) != 0x080683e0:
        raise ValueError("missing transport")
    return {"ok": True, "pack": word(word(0x20006e24)) & 255,
            "slot": word(word(p + 68) + 68), "running": word(t + 16) & 255,
            "step6": int(bus.ReadByte(store + 0x30e)) & 63,
            "level": int(bus.ReadByte(store + 0x28d30))}
