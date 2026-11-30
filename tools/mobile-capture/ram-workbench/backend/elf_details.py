"""Bounded offline ELF metadata expansion. Never loads executable code or external debug links."""
from itertools import islice
from pathlib import PurePath, PureWindowsPath

SEGMENTS = 128
SYMBOLS = 256
UNITS = 128
DEBUG_BYTES = 32 * 1024**2
DEBUG_LINE_BYTES = 2 * 1024**2
NOTE_BYTES = 1024**2
DIE_ROWS = 128
LINE_ROWS = 160
LINE_ENTRIES = 100000


def short(value, limit=512):
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return str(value)[:limit]


def basename(value):
    return PureWindowsPath(PurePath(short(value)).name).name


def build_ids(notes):
    identifiers = set()
    for note in notes.iter_notes():
        if note["n_name"] == "GNU" and note["n_type"] == "NT_GNU_BUILD_ID":
            value = note["n_desc"]
            if isinstance(value, str) and len(value) <= 128:
                identifiers.add(value)
    return identifiers


def line_locations(lines):
    files = lines.header["file_entry"]
    version = lines.header["version"]
    for entry in lines.get_entries():
        state = entry.state
        if state is None:
            continue
        index = state.file if version >= 5 else state.file - 1
        name = basename(files[index].name) if 0 <= index < len(files) else "unknown"
        yield state, short(f"{name}:{state.line}") if state.line is not None else name


def dwarf_rows(dwarf, addresses):
    rows, locations = [], {}
    die_count = line_count = inspected = 0
    truncated = False
    for index, cu in enumerate(islice(dwarf.iter_CUs(), UNITS + 1)):
        if index == UNITS:
            truncated = True
            break
        die = cu.get_top_DIE()
        attr = die.attributes.get("DW_AT_name")
        name = basename(attr.value) if attr else "unknown"
        rows.append([f"DWARF CU {index}", short(f"version={cu['version']}; source={name}; offset=0x{cu.cu_offset:x}")])
        for count, child in enumerate(islice(cu.iter_DIEs(), 4097)):
            if count == 4096 or die_count == DIE_ROWS:
                truncated = True
                break
            if child.tag is None:
                continue
            symbol = child.attributes.get("DW_AT_name")
            detail = short(symbol.value) if symbol is not None else ""
            rows.append([f"DIE 0x{child.offset:x} {child.tag}", detail])
            die_count += 1
        if inspected >= LINE_ENTRIES:
            truncated = True
            continue
        lines = dwarf.line_program_for_CU(cu)
        if lines is None:
            continue
        previous = None
        for state, location in line_locations(lines):
            if inspected >= LINE_ENTRIES:
                truncated = True
                break
            inspected += 1
            if previous is not None and state.address > previous[0]:
                for address in addresses:
                    if previous[0] <= address < state.address:
                        locations.setdefault(address, previous[1])
            if state.end_sequence:
                previous = None
                continue
            if line_count < LINE_ROWS:
                rows.append([f"Line 0x{state.address:x}", location])
                line_count += 1
            else:
                truncated = True
            previous = state.address, location
    return rows, truncated, locations


def details(elf, sections, addresses=()):
    rows = []
    truncated = elf.num_segments() > SEGMENTS
    identifiers = set()
    for index in range(min(elf.num_segments(), SEGMENTS)):
        segment = elf.get_segment(index)
        rows.append([f"Segment {index} {segment['p_type']}",
                     f"file offset=0x{segment['p_offset']:x}; file={segment['p_filesz']}; memory={segment['p_memsz']}; flags={segment['p_flags']}"])
        if segment["p_type"] == "PT_NOTE":
            if segment["p_filesz"] <= NOTE_BYTES:
                identifiers.update(build_ids(segment))
            else:
                truncated = True
    remaining = SYMBOLS
    symbols = {}
    for section in sections:
        if section["sh_type"] == "SHT_NOTE" and section.name == ".note.gnu.build-id":
            if section["sh_size"] <= NOTE_BYTES:
                identifiers.update(build_ids(section))
            else:
                truncated = True
        if section['sh_type'] not in ("SHT_SYMTAB", "SHT_DYNSYM"):
            continue
        count = section.num_symbols()
        if count > remaining:
            truncated = True
        for symbol in islice(section.iter_symbols(), remaining):
            rows.append(["Symbol " + short(symbol.name, 505),
                         short(f"{section.name}; {symbol['st_info']['type']}; value=0x{symbol['st_value']:x}; size={symbol['st_size']}; section={symbol['st_shndx']}")])
            remaining -= 1
            if symbol["st_info"]["type"] in ("STT_FUNC", "STT_GNU_IFUNC") and symbol["st_shndx"] != "SHN_UNDEF":
                start, size = symbol["st_value"], symbol["st_size"]
                for address in addresses:
                    if address == start or start < address < start + size:
                        previous = symbols.get(address)
                        if previous is None or start > previous[0]:
                            symbols[address] = start, short(symbol.name)
    rows.extend(["Build ID", value] for value in sorted(identifiers)[:8])
    truncated |= len(identifiers) > 8
    locations = {}
    if not elf.has_dwarf_info(strict=True):
        rows.append(["DWARF compilation units", "No embedded debug info"])
    else:
        debug = [s for s in sections if s.name.startswith((".debug_", ".zdebug_")) or
                 s.name in (".eh_frame", ".gnu_debugaltlink")]
        if (any(s.name.startswith(".zdebug_") or s["sh_flags"] & 0x800 for s in debug)
                or sum(s["sh_size"] for s in debug) > DEBUG_BYTES
                or any(s.name == ".debug_line" and s["sh_size"] > DEBUG_LINE_BYTES for s in debug)):
            rows.append(["DWARF compilation units", "Skipped: compressed or oversized debug sections"])
            truncated = True
        elif elf.header["e_type"] == "ET_REL":
            rows.append(["DWARF compilation units", "Skipped: relocatable object; inspect linked binary instead"])
            truncated = True
        else:
            dwarf = elf.get_dwarf_info(relocate_dwarf_sections=False, follow_links=False)
            entries, limited, locations = dwarf_rows(dwarf, addresses)
            rows.extend(entries)
            truncated |= limited
    for address in addresses:
        symbol = symbols.get(address)
        location = locations.get(address)
        parts = [f"{symbol[1]}+0x{address - symbol[0]:x}" if symbol else None, location]
        rows.append([f"Address 0x{address:x}", short(" · ".join(filter(None, parts)) or "Unresolved in inspected metadata")])
    return rows, truncated
