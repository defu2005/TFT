"""Analyze local, authorized evidence without attaching to or executing a target."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event, Thread
import time

SCHEMA = "tft.lab.offline-analysis.v1"
MAX_SOURCE = 512 * 1024**2
MAX_REPORT = 1024**2
MAX_ROWS = 1000
MAX_CELL = 512
TOOL_TIMEOUT = 60
MAX_TOOL_STDERR = 64 * 1024
COLUMNS = ("ts_ns", "upid", "pid", "process_name", "anon_rss_bytes",
           "file_rss_bytes", "shmem_rss_bytes", "swap_bytes")
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")


def fingerprint(path):
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_SOURCE:
        raise ValueError("Provide a nonempty local evidence file of at most 512 MiB.")
    with path.open("rb") as stream:
        return {"sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                "size_bytes": os.fstat(stream.fileno()).st_size}


def run_tool(binary, *args):
    binary = Path(binary).resolve(strict=True)
    if not binary.is_file():
        raise ValueError("Expected a trusted, locally installed tool binary.")
    env = dict(os.environ, DEBUGINFOD_URLS="")
    env.pop("LLVM_SYMBOLIZER_OPTS", None)
    command = [str(binary), *args]
    overflow = Event()
    read_error = Event()
    stdout, stderr = bytearray(), bytearray()

    def drain(pipe, data, limit):
        try:
            while not overflow.is_set():
                block = pipe.read(min(65536, limit + 1 - len(data)))
                if not block:
                    return
                data.extend(block)
                if len(data) > limit:
                    overflow.set()
                    return
        except OSError:
            read_error.set()

    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, bufsize=0) as worker:
        readers = [Thread(target=drain, args=(pipe, data, limit), daemon=True)
                   for pipe, data, limit in ((worker.stdout, stdout, MAX_REPORT),
                                              (worker.stderr, stderr, MAX_TOOL_STDERR))]
        deadline = time.monotonic() + TOOL_TIMEOUT
        for reader in readers:
            reader.start()
        try:
            while worker.poll() is None or any(reader.is_alive() for reader in readers):
                if overflow.is_set() or read_error.is_set():
                    break
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, TOOL_TIMEOUT)
                overflow.wait(min(0.02, max(0, deadline - time.monotonic())))
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=3)
            for reader in readers:
                reader.join(timeout=0.2)
        if overflow.is_set():
            raise ValueError("Tool exceeded stdout/stderr limit.")
        if read_error.is_set() or any(reader.is_alive() for reader in readers):
            raise ValueError("Tool output stream was not completely received.")
        if worker.returncode:
            detail = bytes(stderr[:1024]).decode("utf-8", "replace").strip()
            raise ValueError(f"Tool failed ({worker.returncode}): {detail}")
        return stdout.decode("utf-8", "strict")


def elf_report(path):
    try:
        import elftools
        from elftools.elf.elffile import ELFFile
        from elftools.common.exceptions import ELFError
        from elf_details import details
    except ImportError as exc:
        raise ValueError("Install the optional pyelftools dependency first.") from exc
    try:
        with path.open("rb") as stream:
            elf = ELFFile(stream)
            rows = [["ELF class", elf.elfclass], ["Machine", elf.header["e_machine"]],
                    ["Type", elf.header["e_type"]], ["Little endian", str(elf.little_endian)],
                    ["Program headers", elf.num_segments()], ["Section headers", elf.num_sections()]]
            if elf.num_sections() > 8192 or elf.num_segments() > 8192:
                raise ValueError("ELF header count exceeds inspection limit.")
            rows.append(["DWARF debug info section present", str(elf.has_dwarf_info(strict=True))])
            sections = [elf.get_section(index) for index in range(elf.num_sections())]
            for section in sections[:256]:
                rows.append(["Section " + section.name[:MAX_CELL - 8],
                             f"{section['sh_type']}; {section['sh_size']} bytes"])
            extra, limited = details(elf, sections)
            rows.extend(extra)
            truncated = limited or len(sections) > 256 or len(rows) > MAX_ROWS
        return elftools.__version__, ["field", "value"], rows[:MAX_ROWS], truncated
    except (ELFError, AssertionError, IndexError, KeyError, TypeError) as exc:
        raise ValueError("Invalid or unsupported ELF/DWARF metadata.") from exc


def lldb_report(path, binary):
    if binary is None:
        raise ValueError("Specify --tool with the installed LLDB binary.")
    version = run_tool(binary, "--version").splitlines()[0]
    # Fixed offline module-list command. No process attach, run, expression, or user commands.
    output = run_tool(binary, "--no-lldbinit", "--batch", "-O",
                      "settings set target.load-script-from-symbol-file false", "-O",
                      "settings set symbols.enable-external-lookup false", "--file", str(path),
                      "-o", "target modules list -v")
    lines = output.splitlines()
    if not lines:
        raise ValueError("LLDB produced no module information.")
    return version, ["module_metadata"], [[line[:MAX_CELL]] for line in lines[:MAX_ROWS]], (
        len(lines) > MAX_ROWS or any(len(line) > MAX_CELL for line in lines))


def perfetto_sql(package):
    if not isinstance(package, str) or len(package) > 255 or not PACKAGE.fullmatch(package):
        raise ValueError("Specify one valid Android package name.")
    return ("INCLUDE PERFETTO MODULE linux.memory.process; "
            "SELECT ts AS ts_ns, upid, pid, process_name, anon_rss AS anon_rss_bytes, "
            "file_rss AS file_rss_bytes, shmem_rss AS shmem_rss_bytes, swap AS swap_bytes "
            "FROM memory_rss_and_swap_per_process "
            f"WHERE (process_name = '{package}' OR process_name GLOB '{package}:*') "
            f"ORDER BY ts, upid LIMIT {MAX_ROWS + 1};")


def parse_perfetto(output, package):
    records = [row for row in csv.reader(io.StringIO(output)) if row]
    if not records or tuple(records[0]) != COLUMNS or len(records) > MAX_ROWS + 2:
        raise ValueError("Unexpected Perfetto CSV schema or row count.")
    rows = []
    for row in records[1:]:
        if len(row) != len(COLUMNS) or not (row[3] == package or row[3].startswith(package + ":")):
            raise ValueError("Unexpected process counter row.")
        converted = []
        for i, value in enumerate(row):
            if len(value) > MAX_CELL:
                raise ValueError("Counter cell too large.")
            if i == 3:
                converted.append(value)
            elif i >= 4 and value in ("", "NULL", "[NULL]", "null", "[null]"):
                converted.append(None)
            elif re.fullmatch(r"[0-9]{1,20}", value):
                converted.append(value)  # preserve 64-bit timestamps and sizes exactly in JS
            else:
                raise ValueError("Invalid numeric memory counter.")
        rows.append(converted)
    return rows[:MAX_ROWS], len(rows) > MAX_ROWS


def analyze(kind, path, binary=None, package=None):
    path = Path(path).resolve(strict=True)
    source = fingerprint(path)
    if kind == "elf":
        version, columns, rows, truncated = elf_report(path)
    elif kind == "lldb":
        version, columns, rows, truncated = lldb_report(path, binary)
    elif kind == "perfetto":
        sql = perfetto_sql(package)
        if binary is None:
            raise ValueError("Specify --tool with the installed native Trace Processor binary.")
        version = run_tool(binary, "--version").strip()[:MAX_CELL]
        rows, truncated = parse_perfetto(run_tool(binary, "query", "--format", "csv", str(path), sql), package)
        columns = list(COLUMNS)
    else:
        raise ValueError("Unsupported analysis kind.")
    if fingerprint(path) != source:
        raise ValueError("Evidence changed during analysis.")
    return dict(schema=SCHEMA, kind=kind, tool_version=str(version)[:MAX_CELL], source=source,
                columns=columns, rows=rows, truncated=truncated, package=package if kind == "perfetto" else None,
                scope="offline_metadata", raw_capture=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("elf", "lldb", "perfetto"))
    parser.add_argument("source", type=Path)
    parser.add_argument("--tool", type=Path)
    parser.add_argument("--package")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        destination = args.output.resolve()
        repo = Path(__file__).resolve().parents[4]
        if destination.is_relative_to(repo) or destination == args.source.resolve() or destination.exists():
            raise ValueError("Choose a new report path outside the repository and source file.")
        report = analyze(args.kind, args.source, args.tool, args.package)
        payload = json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2).encode("utf-8")
        if len(payload) > MAX_REPORT:
            raise ValueError("Report exceeds 1 MiB.")
        with destination.open("xb") as stream:
            stream.write(payload)
    except (OSError, ValueError, subprocess.SubprocessError, IndexError) as exc:
        parser.exit(2, f"Offline analysis failed: {exc}\n")
    print(destination)


if __name__ == "__main__":
    main()
