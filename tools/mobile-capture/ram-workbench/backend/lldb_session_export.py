"""Export metadata from an operator-authorized, already stopped LLDB session.

The debugger owns attach. The explicit detach command checks session identity first.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shlex
import time

SCHEMA = "tft.lab.lldb-session.v1"
MAX_MODULES = 256
MAX_THREADS = 128
MAX_REPORT = 1024 * 1024
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
COLUMNS = ["category", "id", "name", "detail"]


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def short(value):
    return str(value)[:512] if value is not None else None


def positive_id(value, label):
    if type(value) is not int or not 0 < value < 2**64 - 1:
        raise ValueError(f"Invalid {label}.")
    return str(value)


def collect(debugger, lldb, package, expected_pid):
    if not isinstance(package, str) or len(package) > 255 or not PACKAGE.fullmatch(package):
        raise ValueError("Provide the authorized app package name.")
    if type(expected_pid) is not int or not 1 <= expected_pid <= 4194304:
        raise ValueError("Provide the PID selected in the authorized debugger.")
    target = debugger.GetSelectedTarget()
    if not target.IsValid():
        raise ValueError("No selected LLDB target.")
    process = target.GetProcess()
    if not process.IsValid() or process.GetState() != lldb.eStateStopped:
        raise ValueError("Select an already stopped debug session; exporter never stops a process.")
    triple = target.GetTriple() or ""
    platform = target.GetPlatform().GetName() or ""
    if platform != "remote-android" and "android" not in triple.lower().split("-"):
        raise ValueError("Select an Android native debug target.")
    if process.GetProcessID() != expected_pid:
        raise ValueError("Selected debugger PID does not match the explicitly chosen PID.")
    stop_id = process.GetStopID()
    # LLDB 18 lacks the dedicated live/core APIs. Its gdb-remote plugin
    # represents a remote connection; core files use separate process plugins.
    short_plugin = getattr(process, "GetShortPluginName", None)
    plugin = short_plugin() if callable(short_plugin) else None
    if not isinstance(plugin, str):
        plugin = process.GetPluginName()
    live_check = getattr(process, "IsLiveDebugSession", None)
    if callable(live_check):
        live = live_check()
        verification = "lldb_live_session_api"
    else:
        core = getattr(process, "GetCoreFile", None)
        if callable(core):
            live = plugin == "gdb-remote" and not core().IsValid()
            verification = "remote_plugin_and_no_core"
        else:
            live = plugin == "gdb-remote" and platform == "remote-android" and type(stop_id) is int and stop_id > 0
            verification = "android_remote_plugin_and_stop"
    if not live:
        raise ValueError("Selected target is not a verified live debug session; core or unsupported LLDB.")
    session_id = positive_id(process.GetUniqueID(), "LLDB session ID")
    thread_count = process.GetNumThreads()
    module_count = target.GetNumModules()
    if any(type(n) is not int or not 0 <= n < 2**32 for n in (thread_count, module_count, stop_id)):
        raise ValueError("Invalid debugger inventory or stop ID.")
    rows = []
    missing = 0
    for index in range(min(thread_count, MAX_THREADS)):
        thread = process.GetThreadAtIndex(index)
        if not thread.IsValid():
            missing += 1
            continue
        tid = positive_id(thread.GetThreadID(), "thread ID")
        detail = "stop_reason=" + str(thread.GetStopReason())
        frame = thread.GetFrameAtIndex(0)
        if frame.IsValid() and isinstance(symbol := frame.GetFunctionName(), str) and symbol:
            detail += " · " + symbol
        rows.append(["thread", tid, short(thread.GetName()), short(detail)])
    for index in range(min(module_count, MAX_MODULES)):
        module = target.GetModuleAtIndex(index)
        if not module.IsValid():
            missing += 1
            continue
        name = module.GetPlatformFileSpec().GetFilename() or module.GetFileSpec().GetFilename()
        rows.append(["module", str(index), short(name), short(module.GetUUIDString())])
    selected = debugger.GetSelectedTarget().GetProcess()
    if (not selected.IsValid() or str(selected.GetUniqueID()) != session_id
            or process.GetState() != lldb.eStateStopped or process.GetStopID() != stop_id
            or process.GetProcessID() != expected_pid or str(process.GetUniqueID()) != session_id):
        raise ValueError("Selected process changed during collection; no report saved.")
    return dict(schema=SCHEMA, kind="lldb_live", scope="debugger_session_metadata", raw_capture=False,
                tool_version=short(lldb.SBDebugger.GetVersionString()), columns=COLUMNS, rows=rows,
                truncated=thread_count > MAX_THREADS or module_count > MAX_MODULES or missing > 0,
                session=dict(package_declared_by_operator=package, pid=str(expected_pid),
                             lldb_process_id=session_id, stop_id=str(stop_id), platform=short(platform),
                             triple=short(triple), plugin=short(plugin), live_check=verification,
                             exported_at=datetime.now(timezone.utc).isoformat(), state="stopped",
                             threads_reported=thread_count, modules_reported=module_count,
                             unavailable_entries=missing, package_ownership_verified=False))


def export_live(debugger, command, result, internal_dict):
    # Imported inside LLDB only. Tests use a fake SB API and never attach.
    import lldb
    parser = ArgumentParser(prog="lab-export-live", add_help=False)
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--package", required=True)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--output", required=True)
    try:
        args = parser.parse_args(shlex.split(command))
        if not args.authorized:
            raise ValueError("Explicit --authorized confirmation is required for your debug session.")
        output = Path(args.output).expanduser().resolve()
        if output.suffix.lower() != ".json" or output.exists():
            raise ValueError("Choose a new local .json report path.")
        repo = Path(__file__).resolve().parents[4] if len(Path(__file__).resolve().parents) > 4 else None
        # When installed in the repository, keep evidence out of Git.
        if repo is not None and (repo / ".git").exists() and output.is_relative_to(repo):
            raise ValueError("Choose a report path outside the repository.")
        report = collect(debugger, lldb, args.package, args.pid)
        payload = json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2).encode("utf-8")
        if len(payload) > MAX_REPORT:
            raise ValueError("Report exceeds 1 MiB.")
        with output.open("xb") as stream:
            stream.write(payload)
        result.AppendMessage(f"Saved debugger metadata: {output}; process remains stopped.")
    except (ValueError, OSError, RuntimeError, TypeError, AttributeError) as exc:
        result.SetError(str(exc))


def __lldb_init_module(debugger, internal_dict):
    debugger.HandleCommand(f"command script add -f {__name__}.export_live lab-export-live")
    debugger.HandleCommand(f"command script add -f {__name__}.detach_live lab-detach-live")
    debugger.HandleCommand(f"command script add -f {__name__}.managed_session lab-managed-session")


def detach_live(debugger, command, result, internal_dict):
    import lldb
    parser = ArgumentParser(prog="lab-detach-live", add_help=False)
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--package", required=True)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--session", required=True, type=int)
    try:
        args = parser.parse_args(shlex.split(command))
        if not args.authorized:
            raise ValueError("Explicit --authorized confirmation is required to detach.")
        report = collect(debugger, lldb, args.package, args.pid)
        process = debugger.GetSelectedTarget().GetProcess()
        if (not process.IsValid() or process.GetProcessID() != args.pid
                or process.GetState() != lldb.eStateStopped or process.GetUniqueID() != args.session
                or str(args.session) != report["session"]["lldb_process_id"]
                or str(process.GetStopID()) != report["session"]["stop_id"]):
            raise ValueError("Selected process or stop changed; no detach attempted.")
        error = process.Detach()
        if not error.Success():
            raise ValueError(error.GetCString() or "Debugger could not detach.")
        result.AppendMessage(f"Detached from PID {args.pid}, LLDB session {args.session}.")
    except (ValueError, OSError, RuntimeError, TypeError, AttributeError) as exc:
        result.SetError(str(exc))


def managed_session(debugger, command, result, internal_dict):
    """Run the dashboard's fixed debugger operations from a private settings file."""
    import lldb

    paths = shlex.split(command)
    if len(paths) != 1:
        result.SetError("Expected the managed session settings file.")
        return
    settings = Path(paths[0])
    staging = settings.parent
    process = None
    process_id = None
    pid = None

    def publish(path, value):
        data = json.dumps(value, ensure_ascii=True, allow_nan=False).encode()
        if len(data) > MAX_REPORT:
            raise ValueError("Debugger report exceeds 1 MiB.")
        pending = path.with_suffix(".tmp")
        pending.write_bytes(data)
        for attempt in range(5):
            try:
                pending.replace(path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.02)

    def status(state, **details):
        publish(staging / "state.json", dict(state=state, **details))

    def run(text):
        response = lldb.SBCommandReturnObject()
        debugger.GetCommandInterpreter().HandleCommand(text, response)
        return response

    def checked(text):
        response = run(text)
        if not response.Succeeded():
            raise ValueError(response.GetError() or "LLDB command failed.")

    try:
        config = json.loads(settings.read_bytes())
        pid = config["pid"]
        package = config["package"]
        port = config["port"]
        lease = config["lease"]
        if (type(pid) is not int or not 1 <= pid <= 4194304 or
                type(port) is not int or not 1 <= port <= 65535 or
                type(lease) is not int or not 5 <= lease <= 240 or
                not isinstance(package, str) or not PACKAGE.fullmatch(package)):
            raise ValueError("Invalid managed-debug settings.")
        debugger.SetAsync(False)
        checked("settings set target.load-script-from-symbol-file false")
        checked("settings set symbols.enable-external-lookup false")
        checked("platform select remote-android")
        executable = (staging / "app_process64").as_posix()
        checked(f'target create --arch aarch64-unknown-linux-android "{executable}"')
        link_deadline = time.monotonic() + 3
        while not (staging / "detach").is_file():
            response = run(f"gdb-remote 127.0.0.1:{port}")
            if response.Succeeded():
                break
            if time.monotonic() >= link_deadline:
                raise ValueError(response.GetError() or "Cannot connect to lldb-server.")
            time.sleep(.1)
        else:
            status("detached")
            return
        process = debugger.GetSelectedTarget().GetProcess()
        if not process.IsValid() or process.GetProcessID() != pid:
            raise ValueError("Remote debugger returned a different PID.")
        process_id = process.GetUniqueID()
        status("connected")
        verified = False
        previous = None
        expires = time.monotonic() + 32
        last_report_stop = None
        while not (staging / "detach").is_file() and time.monotonic() < expires:
            state = process.GetState()
            if not process.is_alive:
                status("exited")
                return
            if not verified and (staging / "verified").is_file():
                verified = True
                expires = time.monotonic() + lease + 2
            if verified and state == lldb.eStateStopped and process.GetStopID() != last_report_stop:
                last_report_stop = process.GetStopID()
                report = collect(debugger, lldb, package, pid)
                stop_id = report["session"]["stop_id"]
                publish(staging / f"stop-{stop_id}.json", report)
                status("stopped", stop_id=stop_id)
            elif verified and state == lldb.eStateRunning and previous != state:
                status("running")
            previous = state
            time.sleep(.05)
        if (not process.IsValid() or process.GetProcessID() != pid or process.GetUniqueID() != process_id):
            raise ValueError("Debugger identity changed before detach.")
        error = process.Detach()
        if not error.Success():
            raise ValueError(error.GetCString() or "Could not detach.")
        process = None
        status("detached")
    except (ValueError, OSError, RuntimeError, TypeError, AttributeError) as exc:
        if process is not None and process.IsValid() and process.is_alive and process.GetProcessID() == pid:
            process.Detach()
        status("failed", detail=short(exc))
        result.SetError(str(exc))
