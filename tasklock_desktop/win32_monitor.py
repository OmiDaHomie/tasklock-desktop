from __future__ import annotations

import ctypes
import os
import signal
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    import psutil
except ImportError:
    psutil = None

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes.wintypes as wintypes
    import winreg
else:
    import fcntl

# Win32 constants
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
TH32CS_SNAPPROCESS = 0x00000002
SW_MINIMIZE = 6
ERROR_ALREADY_EXISTS = 183
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value if IS_WINDOWS else -1

IGNORED_SYSTEM_PROCESSES = frozenset(
    {
        "explorer.exe",
        "dwm.exe",
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "services.exe",
        "lsass.exe",
        "svchost.exe",
        "sihost.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "searchapp.exe",
        "textinputhost.exe",
        "lockapp.exe",
        "taskmgr.exe",
        "conhost.exe",
        "applicationframehost.exe",
        "system",
        "idle",
    }
)

COMMON_DESKTOP_APPS: list[tuple[str, str]] = [
    ("discord.exe", "Discord"),
    ("spotify.exe", "Spotify"),
    ("steam.exe", "Steam"),
    ("riotclientux.exe", "Riot Client"),
    ("chrome.exe", "Google Chrome"),
    ("msedge.exe", "Microsoft Edge"),
    ("firefox.exe", "Mozilla Firefox"),
    ("brave.exe", "Brave Browser"),
    ("opera.exe", "Opera"),
    ("telegram.exe", "Telegram"),
    ("whatsapp.exe", "WhatsApp"),
    ("slack.exe", "Slack"),
    ("epicgameslauncher.exe", "Epic Games Launcher"),
    ("battle.net.exe", "Battle.net"),
    ("vlc.exe", "VLC Media Player"),
]

# Maps a selected app executable to related UI/helper executables spawned by that app
PROCESS_ALIASES: dict[str, set[str]] = {
    "steam.exe": {"steam.exe", "steamwebhelper.exe", "steamservice.exe", "steamerrorreporter.exe"},
    "steamwebhelper.exe": {"steam.exe", "steamwebhelper.exe", "steamservice.exe", "steamerrorreporter.exe"},
    "riot client.exe": {
        "riot client.exe",
        "riotclientux.exe",
        "riotclientuxrender.exe",
        "riotclientservices.exe",
    },
    "riotclientux.exe": {
        "riot client.exe",
        "riotclientux.exe",
        "riotclientuxrender.exe",
        "riotclientservices.exe",
    },
    "riotclientservices.exe": {
        "riot client.exe",
        "riotclientux.exe",
        "riotclientuxrender.exe",
        "riotclientservices.exe",
    },
    "discord.exe": {"discord.exe", "discordptb.exe", "discordcanary.exe"},
    "epicgameslauncher.exe": {"epicgameslauncher.exe", "epicwebhelper.exe"},
    "battle.net.exe": {"battle.net.exe", "battle.net helper.exe"},
}

# Collapses helper/service/variant executables into a single user-friendly app entry
CANONICAL_APP_GROUP: dict[str, tuple[str, str]] = {
    "steam.exe": ("steam.exe", "Steam"),
    "steamwebhelper.exe": ("steam.exe", "Steam"),
    "steamservice.exe": ("steam.exe", "Steam"),
    "steamerrorreporter.exe": ("steam.exe", "Steam"),
    "riot client.exe": ("riotclientux.exe", "Riot Client"),
    "riotclientux.exe": ("riotclientux.exe", "Riot Client"),
    "riotclientuxrender.exe": ("riotclientux.exe", "Riot Client"),
    "riotclientservices.exe": ("riotclientux.exe", "Riot Client"),
    "discord.exe": ("discord.exe", "Discord"),
    "discordptb.exe": ("discord.exe", "Discord"),
    "discordcanary.exe": ("discord.exe", "Discord"),
    "epicgameslauncher.exe": ("epicgameslauncher.exe", "Epic Games Launcher"),
    "epicwebhelper.exe": ("epicgameslauncher.exe", "Epic Games Launcher"),
    "battle.net.exe": ("battle.net.exe", "Battle.net"),
    "battle.net helper.exe": ("battle.net.exe", "Battle.net"),
    "whatsapp.exe": ("whatsapp.root.exe", "WhatsApp"),
    "whatsapp.root.exe": ("whatsapp.root.exe", "WhatsApp"),
}

_NON_DISTRACTING_PREFIXES = (
    "amd",
    "atie",
    "radeon",
    "nv",
    "nvidia",
    "intel",
    "realtek",
    "asus",
    "armoury",
    "aura",
    "rog",
    "vgtray",
    "vgc",
    "ovr",
    "oculus",
    "defender",
    "securityhealth",
    "msmpeng",
    "nissrv",
    "smartscreen",
    "search",
    "shell",
    "systemsettings",
    "taskhost",
    "ctfmon",
    "dllhost",
    "smss",
    "spoolsv",
    "audiodg",
    "fontdrvhost",
    "lsaiso",
    "ngciso",
    "wmi",
    "wudf",
    "vmcompute",
    "vmms",
    "crossdeviceresume",
    "backgroundtaskhost",
    "appactions",
    "acpower",
    "tabtip",
    "officeclicktorun",
    "onedrive",
    "msdtc",
    "auep",
    "cpumetrics",
    "presentmon",
    "remotedesktopcompanion",
    "windhawk",
    "node",
    "postgres",
    "pg_",
    "ollama",
    "language_server",
    "antigravity",
    "ms-teams",
    "teams",
    "7z",
    "cmmgr32",
    "fsquirt",
    "gethelp",
    "iediag",
    "install",
    "licensemanager",
    "mso",
    "docker",
)

_NON_DISTRACTING_KEYWORDS = (
    "vpn",
    "driver",
    "redistributable",
    "runtime",
    "sdk",
    "framework",
    "antivirus",
    "security",
    "telemetry",
    "diagnostics",
    "chipset",
    "audio",
    "bluetooth",
    "ethernet",
    "wireless",
    "graphics",
    "control panel",
    "power",
    "companion",
    "host",
    "daemon",
    "server",
    "install manager",
    "installer",
)


def _is_non_distracting_app(proc: str, display_name: str = "") -> bool:
    low_proc = proc.lower()
    if low_proc in CANONICAL_APP_GROUP or any(low_proc == p for p, _ in COMMON_DESKTOP_APPS):
        return False
    low_disp = display_name.lower()
    if low_proc.startswith(_NON_DISTRACTING_PREFIXES) or low_disp.startswith("amd "):
        return True
    return any(kw in low_proc or kw in low_disp for kw in _NON_DISTRACTING_KEYWORDS)

_HELPER_SUBSTRINGS = (
    "helper",
    "service",
    "updater",
    "update.exe",
    "crash",
    "reporter",
    "broker",
    "overlay",
    "webview",
    "python.exe",
    "pythonw.exe",
    "powershell",
    "cmd.exe",
)


def _is_unmapped_helper_exe(proc: str) -> bool:
    low = proc.lower()
    if low in CANONICAL_APP_GROUP:
        return False
    return any(tok in low for tok in _HELPER_SUBSTRINGS)


def expand_blocked_processes(blocked_processes: set[str]) -> set[str]:
    """Expands blocked process names with known UI/helper aliases (e.g. Steam -> steamwebhelper.exe)."""
    expanded: set[str] = set()
    for proc in blocked_processes:
        low = proc.lower()
        expanded.add(low)
        if low in PROCESS_ALIASES:
            expanded.update(PROCESS_ALIASES[low])
    return expanded


if IS_WINDOWS:

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _kernel32_last_err = ctypes.WinDLL("kernel32", use_last_error=True)

    _kernel32_last_err.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32_last_err.CreateMutexW.restype = wintypes.HANDLE

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

    _kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _kernel32.Process32FirstW.restype = wintypes.BOOL

    _kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _kernel32.Process32NextW.restype = wintypes.BOOL

    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND

    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int

    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int

    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL

    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL

    _ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL


@dataclass(frozen=True)
class ForegroundWindowInfo:
    hwnd: int
    pid: int
    process_name: str
    window_title: str


@dataclass(frozen=True)
class DesktopAppCandidate:
    process_name: str
    display_name: str
    source: str  # "Running", "Installed", or "Popular"


def _get_process_image_name(pid: int) -> Optional[str]:
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf_len = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return Path(buf.value).name.lower()
        return None
    finally:
        _kernel32.CloseHandle(handle)


def get_active_blocked_process_psutil(
    blocked_processes: set[str],
) -> Optional[ForegroundWindowInfo]:
    """
    Cross-platform fallback (macOS/Linux) using psutil to detect any running
    blacklisted process.
    """
    if psutil is None or not blocked_processes:
        return None
    own_pid = os.getpid()
    normalized = {p.lower() for p in blocked_processes}
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pid = proc.info.get("pid")
            name = (proc.info.get("name") or "").lower()
            if not pid or pid == own_pid or not name:
                continue
            if name in normalized or name.removesuffix(".exe") in normalized:
                return ForegroundWindowInfo(
                    hwnd=0,
                    pid=int(pid),
                    process_name=name,
                    window_title=proc.info.get("name") or name,
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return None


def get_foreground_window_info(
    blocked_processes: Optional[set[str]] = None,
) -> Optional[ForegroundWindowInfo]:
    """
    Returns metadata for the active foreground window on Windows (Win32),
    or falls back to psutil process scanning on macOS/Linux.
    """
    if not IS_WINDOWS:
        return get_active_blocked_process_psutil(blocked_processes or set())

    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return None

    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None

    proc_name = _get_process_image_name(pid.value)
    if not proc_name:
        return None

    title_len = _user32.GetWindowTextLengthW(hwnd)
    title = ""
    if title_len > 0:
        buf = ctypes.create_unicode_buffer(title_len + 1)
        _user32.GetWindowTextW(hwnd, buf, title_len + 1)
        title = buf.value

    return ForegroundWindowInfo(
        hwnd=int(hwnd),
        pid=int(pid.value),
        process_name=proc_name,
        window_title=title,
    )


def minimize_window(hwnd: int) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    return bool(_user32.ShowWindow(hwnd, SW_MINIMIZE))


def terminate_process(pid: int) -> bool:
    """Safely terminates a non-self process by PID."""
    if not pid or pid == os.getpid():
        return False
    if IS_WINDOWS:
        handle = _kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if handle:
            try:
                return bool(_kernel32.TerminateProcess(handle, 1))
            finally:
                _kernel32.CloseHandle(handle)
    if psutil is not None:
        try:
            psutil.Process(pid).terminate()
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False
    if not IS_WINDOWS:
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            return False
    return False


def terminate_process_family(pid: int, process_name: str) -> bool:
    """
    Terminates the target PID and all sibling processes matching the same
    application/alias group (e.g. all Discord.exe or steamwebhelper.exe processes).
    """
    terminated_any = terminate_process(pid)
    if psutil is None or not process_name:
        return terminated_any

    own_pid = os.getpid()
    targets = expand_blocked_processes({process_name.lower()})
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            p_pid = proc.info.get("pid")
            p_name = (proc.info.get("name") or "").lower()
            if not p_pid or p_pid == own_pid or p_name in IGNORED_SYSTEM_PROCESSES:
                continue
            if p_name in targets:
                if terminate_process(int(p_pid)):
                    terminated_any = True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return terminated_any


def list_running_process_names() -> set[str]:
    """Enumerates active process executable names."""
    if not IS_WINDOWS:
        if psutil is None:
            return set()
        found_posix: set[str] = set()
        own_pid = os.getpid()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid = proc.info.get("pid")
                name = (proc.info.get("name") or "").lower()
                if pid and pid != own_pid and name and name not in IGNORED_SYSTEM_PROCESSES:
                    found_posix.add(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return found_posix

    snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return set()

    found: set[str] = set()
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        if _kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                exe_name = entry.szExeFile.lower()
                if (
                    exe_name.endswith(".exe")
                    and exe_name not in IGNORED_SYSTEM_PROCESSES
                    and entry.th32ProcessID != os.getpid()
                ):
                    found.add(exe_name)
                if not _kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        _kernel32.CloseHandle(snapshot)
    return found


def _is_ignored_exe(exe_name: str) -> bool:
    low = exe_name.lower()
    return (
        not low.endswith(".exe")
        or low in IGNORED_SYSTEM_PROCESSES
        or low.startswith("unins")
        or "uninstall" in low
        or "setup" in low
    )


def _list_uninstall_apps() -> tuple[dict[str, str], dict[str, str]]:
    """
    Reads Windows Uninstall registry keys.
    Returns (exe_to_display, display_lower_to_install_location).
    """
    apps: dict[str, str] = {}
    install_locations: dict[str, str] = {}
    uninstall_paths = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for subkey_path in uninstall_paths:
            try:
                with winreg.OpenKey(root, subkey_path) as key:
                    count = winreg.QueryInfoKey(key)[0]
                    for i in range(count):
                        try:
                            subname = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, subname) as sk:
                                try:
                                    dname, _ = winreg.QueryValueEx(sk, "DisplayName")
                                except OSError:
                                    continue
                                if not isinstance(dname, str):
                                    continue
                                display = dname.strip()
                                if not display:
                                    continue

                                exe = ""
                                try:
                                    icon, _ = winreg.QueryValueEx(sk, "DisplayIcon")
                                    if isinstance(icon, str):
                                        icon_path = icon.split(",")[0].strip().strip('"')
                                        if icon_path.lower().endswith(".exe"):
                                            exe = Path(icon_path).name.lower()
                                except OSError:
                                    pass

                                if exe and not _is_ignored_exe(exe):
                                    apps.setdefault(exe, display)
                                else:
                                    try:
                                        loc, _ = winreg.QueryValueEx(sk, "InstallLocation")
                                        if isinstance(loc, str) and loc.strip():
                                            install_locations.setdefault(
                                                display.lower(), loc.strip().strip('"')
                                            )
                                    except OSError:
                                        pass
                        except OSError:
                            continue
            except OSError:
                continue
    return apps, install_locations


def _scan_lnk_stems(root_dir: Path, max_depth: int = 3) -> list[str]:
    """Fast depth-limited Start Menu .lnk stem collector without reading file contents."""
    stems: list[str] = []
    skip_words = ("uninstall", "readme", "manual", "help", "website", "documentation")
    stack: list[tuple[Path, int]] = [(root_dir, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    low = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False):
                        if depth < max_depth and not any(w in low for w in skip_words):
                            stack.append((Path(entry.path), depth + 1))
                    elif low.endswith(".lnk") and not any(w in low for w in skip_words):
                        stems.append(Path(entry.name).stem)
        except OSError:
            continue
    return stems


def list_start_menu_apps(
    install_locations: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    """
    Scans Start Menu .lnk names and matches them against known desktop apps
    or Uninstall InstallLocation directories without external libraries.
    """
    dirs: list[Path] = [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    ]
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")

    common_by_name = {display.lower(): (proc, display) for proc, display in COMMON_DESKTOP_APPS}
    apps: dict[str, str] = {}
    locations = install_locations or {}

    for start_dir in dirs:
        if not start_dir.is_dir():
            continue
        for stem in _scan_lnk_stems(start_dir):
            stem_low = stem.lower()
            if stem_low in common_by_name:
                proc, display = common_by_name[stem_low]
                apps.setdefault(proc, display)
                continue

            for cname, (proc, display) in common_by_name.items():
                if cname in stem_low or stem_low in cname:
                    apps.setdefault(proc, stem)
                    break

            loc = locations.get(stem_low)
            if loc and os.path.isdir(loc):
                try:
                    with os.scandir(loc) as entries:
                        for entry in entries:
                            if entry.is_file(follow_symlinks=False) and not _is_ignored_exe(
                                entry.name
                            ):
                                apps.setdefault(entry.name.lower(), stem)
                                break
                except OSError:
                    pass
    return apps


def list_registry_installed_apps() -> dict[str, str]:
    """Reads registered desktop executables from Windows App Paths and Uninstall."""
    if not IS_WINDOWS:
        return {}
    apps: dict[str, str] = {}
    subkey_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, subkey_path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        name = winreg.EnumKey(key, i)
                        proc = name.lower()
                        if not _is_ignored_exe(proc):
                            display = Path(name).stem.replace("_", " ").title()
                            apps.setdefault(proc, display)
                    except OSError:
                        continue
        except OSError:
            continue

    uninstall_apps, install_locations = _list_uninstall_apps()
    for proc, display in uninstall_apps.items():
        apps.setdefault(proc, display)
    for proc, display in list_start_menu_apps(install_locations).items():
        apps.setdefault(proc, display)
    return apps


def list_visible_window_process_names() -> set[str]:
    """
    On Windows, enumerates only processes that currently own a visible top-level
    window with a non-empty title (filters out background daemons/drivers/services).
    """
    if not IS_WINDOWS:
        return list_running_process_names()

    found: set[str] = set()
    own_pid = os.getpid()

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not _user32.IsWindowVisible(hwnd):
            return True
        if _user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or pid.value == own_pid:
            return True
        proc = _get_process_image_name(pid.value)
        if proc and proc.endswith(".exe") and proc not in IGNORED_SYSTEM_PROCESSES:
            found.add(proc)
        return True

    _user32.EnumWindows(_ENUM_WINDOWS_PROC(_callback), 0)
    return found


def discover_desktop_apps() -> list[DesktopAppCandidate]:
    """
    Builds a deduplicated, user-friendly list of distracting desktop apps
    (excluding drivers, VPNs, Windows internals, and background services).
    """
    candidates: dict[str, DesktopAppCandidate] = {}

    def _upsert(raw_proc: str, default_display: str, source: str) -> None:
        low = raw_proc.lower()
        if _is_unmapped_helper_exe(low):
            return
        if low in CANONICAL_APP_GROUP:
            proc, display = CANONICAL_APP_GROUP[low]
        else:
            proc, display = low, default_display

        if _is_non_distracting_app(proc, display):
            return

        existing = candidates.get(proc)
        if existing is None:
            candidates[proc] = DesktopAppCandidate(
                process_name=proc,
                display_name=display,
                source=source,
            )
        elif source == "Running" or (source == "Installed" and existing.source == "Popular"):
            candidates[proc] = DesktopAppCandidate(
                process_name=proc,
                display_name=existing.display_name if proc in CANONICAL_APP_GROUP else display,
                source=source,
            )

    for proc, display in COMMON_DESKTOP_APPS:
        _upsert(proc, display, "Popular")

    for proc, display in list_registry_installed_apps().items():
        _upsert(proc, display, "Installed")

    for proc in list_visible_window_process_names():
        fallback_display = Path(proc).stem.title()
        _upsert(proc, fallback_display, "Running")

    return sorted(
        candidates.values(),
        key=lambda c: (0 if c.source == "Running" else 1, c.display_name.lower()),
    )


class SingleInstanceGuard:
    """Cross-platform single-instance guard (Win32 Mutex on Windows, flock on POSIX)."""

    DEFAULT_MUTEX_NAME = r"Local\TaskLockDesktopMutex"

    def __init__(self, mutex_name: str = DEFAULT_MUTEX_NAME) -> None:
        self.mutex_name = mutex_name
        self._handle: Optional[int] = None
        self._lock_file = None
        self._already_running: bool = False

    def acquire(self) -> bool:
        """Acquires the lock. Returns True if this is the primary instance."""
        if IS_WINDOWS:
            if self._handle is not None:
                return not self._already_running
            handle = _kernel32_last_err.CreateMutexW(None, False, self.mutex_name)
            last_err = ctypes.get_last_error()
            if not handle:
                return False
            if last_err == ERROR_ALREADY_EXISTS:
                _kernel32.CloseHandle(handle)
                self._handle = None
                self._already_running = True
                return False
            self._handle = int(handle)
            self._already_running = False
            return True

        if self._lock_file is not None:
            return not self._already_running
        lock_path = Path(tempfile.gettempdir()) / "tasklock_desktop.lock"
        f = open(lock_path, "w")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._lock_file = f
            self._already_running = False
            return True
        except OSError:
            f.close()
            self._already_running = True
            return False

    @property
    def is_primary(self) -> bool:
        if IS_WINDOWS:
            return self._handle is not None and not self._already_running
        return self._lock_file is not None and not self._already_running

    def release(self) -> None:
        if IS_WINDOWS:
            if self._handle is not None:
                _kernel32.CloseHandle(self._handle)
                self._handle = None
                self._already_running = False
        else:
            if self._lock_file is not None:
                try:
                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
                finally:
                    self._lock_file.close()
                    self._lock_file = None
                    self._already_running = False

    def __enter__(self) -> "SingleInstanceGuard":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()


class BlockerEngine:
    """
    Stateful foreground-window evaluator with debouncing so the lock overlay
    never flickers or triggers recursively on TaskLock itself.
    """

    def __init__(
        self,
        own_pid: Optional[int] = None,
        debounce_seconds: float = 1.5,
    ) -> None:
        self.own_pid = own_pid if own_pid is not None else os.getpid()
        self.debounce_seconds = debounce_seconds
        self._last_blocked_proc: Optional[str] = None
        self._last_trigger_time: float = 0.0

    def should_intercept(
        self,
        info: Optional[ForegroundWindowInfo],
        blocked_processes: set[str],
        incomplete_count: int,
        now: Optional[float] = None,
    ) -> bool:
        if info is None or incomplete_count <= 0:
            return False

        if info.pid == self.own_pid:
            return False

        proc = info.process_name.lower()
        if proc in IGNORED_SYSTEM_PROCESSES:
            return False

        expanded_blocked = expand_blocked_processes(blocked_processes)
        if proc not in expanded_blocked:
            return False

        current_time = now if now is not None else time.monotonic()
        if (
            proc == self._last_blocked_proc
            and (current_time - self._last_trigger_time) < self.debounce_seconds
        ):
            return False

        self._last_blocked_proc = proc
        self._last_trigger_time = current_time
        return True
