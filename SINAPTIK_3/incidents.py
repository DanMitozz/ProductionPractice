import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
import pandas as pd
from main import DB, OUT, read

APP = re.compile(r"\s*20\d\d-\d\d-\d\dT.*\.log", re.I)
STAMP = re.compile(rb"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?")
EVENTS = {
    "start": rb"Updating animation state from: (?:disconnected|disconnecting) to connecting",
    "success": rb"Updating animation state from: connecting to connected",
    "failed": rb"Updating animation state from: connecting to disconnected",
    "interrupted": rb"Updating animation state from: connecting to disconnecting",
    "api_timeout": rb"ErrorType: DioExceptionType\.(?:connectionTimeout|receiveTimeout|sendTimeout)",
    "dns": rb"Failed host lookup:",
    "reset": rb"Connection reset by peer",
    "config_error": rb"Error getting server config:",
    "appinfo_start": rb"App init step started: fetchAppInfo\b",
    "appinfo_failed": rb"App init step failed: fetchAppInfo\b",
    "appinfo_401": rb"Received 401 error for (?:api/)?v\d+/app/info\b",
    "auth401": rb"Received 401 error for (?:api/)?v\d+/auth/verify\b",
    "traffic_limit": rb"Realtime disconnect received from websocket .*?reason=DisconnectReason\.trafficLimitReached\b",
    "time_limit": rb"Realtime disconnect received from websocket .*?reason=DisconnectReason\.timeLimitReached\b",
}
ANCHORS = {
    "start": b"updating animation state from: ",
    "success": b"updating animation state from: ",
    "failed": b"updating animation state from: ",
    "interrupted": b"updating animation state from: ",
    "api_timeout": b"errortype: dioexceptiontype.",
    "dns": b"failed host lookup:",
    "reset": b"connection reset by peer",
    "config_error": b"error getting server config:",
    "appinfo_start": b"app init step started:",
    "appinfo_failed": b"app init step failed:",
    "appinfo_401": b"received 401 error for",
    "auth401": b"received 401 error for",
    "traffic_limit": b"realtime disconnect received from websocket",
    "time_limit": b"realtime disconnect received from websocket",
}
PATTERNS = {key: re.compile(value, re.I) for key,value in EVENTS.items()}
NATIVE = re.compile(rb"totalDownloadedFinal\s+([-\d.]+)(?:\s*([KMG]i?B|bytes))?", re.I)
KINDS = {"api_timeout", "dns", "reset", "config_error"}
END = {"success", "failed", "interrupted"}

def event_offsets(content):
    lower = content.lower()
    events = []
    for event, anchor in ANCHORS.items():
        offset = lower.find(anchor)
        while offset != -1:
            if PATTERNS[event].match(content, offset):
                events.append((offset,event))
            offset = lower.find(anchor,offset+len(anchor))
    return sorted(events)

def main():
    report = Counter()
    files = Counter()
    markers = Counter()
    archive_markers = Counter()
    user_markers = defaultdict(set)
    date_bounds = []
    observed_attempts = {}
    seen_app_events = defaultdict(set)
    attempt_users = defaultdict(set)
    boot = Counter()
    counter_units = Counter()
    archives_users = set()
    app_users = set()
    with zipfile.ZipFile(DB / "logs.zip") as outer:
        for index, name in enumerate(n for n in outer.namelist() if n.lower().endswith(".zip")):
            report["bundles"] += 1
            account = int(name.split("/")[1])
            archives_users.add(account)
            found = set()
            try:
                with zipfile.ZipFile(io.BytesIO(outer.read(name))) as bundle:
                    for member in bundle.infolist():
                        if member.is_dir():
                            continue
                        label = member.filename.rsplit("/", 1)[-1]
                        kind = ("app" if APP.fullmatch(label) else
                                "native" if label == "peepster_logs.txt" else
                                "access" if label == "vpn_access_log.txt" else
                                "tunnel_error" if label == "vpn_error_log.txt" else "other")
                        files[kind] += 1
                        if kind == "native":
                            with bundle.open(member) as f:
                                for m in NATIVE.finditer(f.read()):
                                    unit = (m[2] or b"(unspecified)").decode().lower()
                                    counter_units[unit] += 1
                                    found.add("native_download_counter")
                        if kind != "app":
                            continue
                        app_users.add(account)
                        found.add("app_file")
                        clean = set()
                        with bundle.open(member) as f:
                            content = f.read()
                        attempts = None
                        appinfo = None
                        # Include only events with parseable timestamps on their own lines.
                        for offset, event in event_offsets(content):
                            line_start = content.rfind(b"\n", 0, offset) + 1
                            stamp = STAMP.search(content, line_start, offset)
                            if not stamp:
                                continue
                            ts = datetime.fromisoformat(stamp[0].decode())
                            identity = (ts, event)
                            if identity in clean:
                                continue
                            clean.add(identity)
                            found.add(event)
                            if identity not in seen_app_events[account]:
                                markers[event] += 1
                                seen_app_events[account].add(identity)
                                date_bounds.append(ts.date())
                            if event == "start":
                                if attempts is not None:
                                    observed_attempts.setdefault((account,attempts[0]), ("no_terminal",set()))
                                attempts = (ts,set())
                            elif attempts is not None:
                                age = (ts-attempts[0]).total_seconds()
                                if 0 <= age <= 60:
                                    if event in KINDS:
                                        attempts[1].add(event)
                                    if event in END:
                                        key = (account,attempts[0])
                                        prior = observed_attempts.get(key)
                                        if prior is None or prior[0] == "no_terminal":
                                            observed_attempts[key] = (event,attempts[1])
                                        elif prior[0] == event:
                                            prior[1].update(attempts[1])
                                        else:
                                            observed_attempts[key] = ("conflicting",set())
                                        attempts = None
                                elif age > 60:
                                    observed_attempts.setdefault((account,attempts[0]), ("no_terminal",set()))
                                    attempts = None
                            if event == "appinfo_start":
                                appinfo = (ts,False)
                                boot["starts"] += 1
                            elif appinfo is not None:
                                age = (ts-appinfo[0]).total_seconds()
                                if not 0 <= age <= 60:
                                    appinfo = None
                                elif event == "appinfo_401" and not appinfo[1]:
                                    boot["start_then_401"] += 1
                                    appinfo = (appinfo[0],True)
                                elif event == "appinfo_failed":
                                    boot["start_then_logged_failure"] += 1
                                    boot["start_401_then_logged_failure"] += appinfo[1]
                                    appinfo = None
                        if attempts is not None:
                            observed_attempts.setdefault((account,attempts[0]), ("no_terminal",set()))
            except (zipfile.BadZipFile, RuntimeError, OSError):
                report["read_errors"] += 1
            archive_markers.update(found)
            for event in found:
                user_markers[event].add(account)
            if (index+1) % 100 == 0:
                print(f"{index+1} incident bundles",flush=True)

    attempt_data = defaultdict(Counter)
    for (account,_), (outcome, errors) in observed_attempts.items():
        attempt_data[outcome]["total"] += 1
        attempt_data[outcome].update(errors)
        if errors:
            attempt_data[outcome]["any_listed_marker"] += 1
        attempt_users[outcome].add(account)
    u = read("users", ["id","role"]).set_index("id")
    matched = u.loc[u.index.isin(archives_users)]
    by_role = matched.role.value_counts().to_dict()
    quota = user_markers["traffic_limit"]
    quota_matches = u.loc[u.index.isin(quota)]
    overlap = {k:len(v & quota) for k,v in user_markers.items() if k != "traffic_limit"}
    output = dict(archive=dict(report), files=dict(files), accounts=len(archives_users),
        accounts_matched=len(matched), matched_by_role=by_role, accounts_with_app_logs=len(app_users),
        event_date_range=[str(min(date_bounds)),str(max(date_bounds))],
        lines=dict(markers), bundles_with_marker=dict(archive_markers),
        accounts_with_marker={k:len(v) for k,v in user_markers.items()},
        connection_attempts={k:dict(v,accounts=len(attempt_users[k])) for k,v in attempt_data.items()},
        startup=dict(boot), traffic_counter_units=dict(counter_units),
        limit_users_join=dict(matched=len(quota_matches),
            by_role=quota_matches.role.value_counts().to_dict(), other_marker_accounts=overlap))
    (OUT / "incidents.json").write_text(json.dumps(output,indent=2),encoding="utf-8")

if __name__ == "__main__":
    main()
