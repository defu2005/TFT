"""Bounded offline ELF metadata expansion. Never loads executable code or external debug links."""
from itertools import islice
from pathlib import PurePath, PureWindowsPath

SEGMENTS = 128
SYMBOLS = 256
UNITS = 128
DEBUG_BYTES = 32 * 1024**2


def short(value, limit=512):
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return str(value)[:limit]


def details(elf, sections):
    rows = []
    truncated = elf.num_segments() > SEGMENTS
    for index in range(min(elf.num_segments(), SEGMENTS)):
        segment = elf.get_segment(index)
        rows.append([f"Segment {index} {segment['p_type']}",
                     f"file offset=0x{segment['p_offset']:x}; file={segment['p_filesz']}; memory={segment['p_memsz']}; flags={segment['p_flags']}"])
    remaining = SYMBOLS
    for section in sections:
        if section['sh_type'] not in ("SHT_SYMTAB", "SHT_DYNSYM"):
            continue
        count = section.num_symbols()
        if count > remaining:
            truncated = True
        for symbol in islice(section.iter_symbols(), remaining):
            rows.append(["Symbol " + short(symbol.name, 505),
                         short(f"{section.name}; {symbol['st_info']['type']}; value=0x{symbol['st_value']:x}; size={symbol['st_size']}; section={symbol['st_shndx']}")])
            remaining -= 1
    if not elf.has_dwarf_info(strict=True):
        rows.append(["DWARF compilation units", "No embedded debug info"])
        return rows, truncated
    # Refuse compressed/oversized debug sections instead of decompressing unbounded data.
    debug = [s for s in sections if s.name.startswith((".debug_", ".zdebug_")) or
             s.name in (".eh_frame", ".gnu_debugaltlink")]
    if (any(s.name.startswith(".zdebug_") or s['sh_flags'] & 0x800 for s in debug)
            or sum(s['sh_size'] for s in debug) > DEBUG_BYTES):
        rows.append(["DWARF compilation units", "Skipped: compressed or oversized debug sections"])
        return rows, True
    if elf.header['e_type'] == "ET_REL":
        rows.append(["DWARF compilation units", "Skipped: relocatable object; inspect linked binary instead"])
        return rows, True
    dwarf = elf.get_dwarf_info(relocate_dwarf_sections=False, follow_links=False)
    for index, cu in enumerate(islice(dwarf.iter_CUs(), UNITS + 1)):
        if index == UNITS:
            truncated = True
            break
        die = cu.get_top_DIE()
        attr = die.attributes.get("DW_AT_name")
        name = short(attr.value) if attr else "unknown"
        # Omit compilation directory, show only the source basename.
        name = PureWindowsPath(PurePath(name).name).name
        rows.append([f"DWARF CU {index}", short(f"version={cu['version']}; source={name}; offset=0x{cu.cu_offset:x}")])
    return rows, truncated
