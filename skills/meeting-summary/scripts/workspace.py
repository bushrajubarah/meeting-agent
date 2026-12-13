#!/usr/bin/env python3
"""Find (and prepare) the user's Meeting Agent folder.

The plugin itself is replaced on every update, so recordings, reports and the
Gemini key live outside it: in the current folder if it already holds
01_recordings, else in $MEETING_AGENT_HOME or "Meeting Agent" in Documents.
Holds everything that differs between macOS and Windows.

Run directly to check the connection and create the folder: prints NET=blocked
and stops if Gemini is unreachable, else WORKSPACE=..., RECORDINGS=..., ENV_FILE=...,
CREATED=yes|no (yes: the folder was just made) and KEY=ok|missing.
  --open-key              open the .env file and the Gemini key page
  --open-recordings       open the recordings folder
  --deliver <FINAL_DIR>   copy the Word report to the Desktop: DESKTOP_FILE=...
"""
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import webbrowser

WINDOWS = os.name == "nt"
KEY_PAGE = "https://aistudio.google.com/apikey"
REPORT = "تقرير الاجتماع.docx"

for _stream in (sys.stdout, sys.stderr):  # Windows consoles cannot print Arabic by default
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

GEMINI = "https://generativelanguage.googleapis.com/"

ENV_TEMPLATE = """# مفتاح Gemini: الصقه بعد علامة = بدون مسافات، واحفظ الملف
GEMINI_API_KEY=

# المودل
GEMINI_MODEL=gemini-3.6-flash
"""


def user_folder(name):
    """Documents or Desktop. On Windows these may be moved into OneDrive."""
    if WINDOWS:
        import winreg
        value = {"Documents": "Personal", "Desktop": "Desktop"}[name]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft"
                                r"\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                path = os.path.expandvars(winreg.QueryValueEx(k, value)[0])
            if os.path.isdir(path):
                return path
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), name)


def open_path(path, text=False):
    if WINDOWS:
        if text:
            subprocess.Popen(["notepad.exe", path])
        else:
            os.startfile(path)
    else:
        subprocess.run(["open"] + (["-a", "TextEdit"] if text else []) + [path], check=True)


def deliver(final_dir):
    final_dir = os.path.abspath(final_dir)
    dest = os.path.join(user_folder("Desktop"), os.path.basename(final_dir) + ".docx")
    shutil.copyfile(os.path.join(final_dir, REPORT), dest)
    return dest


def find():
    cwd = os.getcwd()
    if os.path.isdir(os.path.join(cwd, "01_recordings")):
        return cwd
    home = os.environ.get("MEETING_AGENT_HOME") or os.path.join(user_folder("Documents"), "Meeting Agent")
    return os.path.abspath(os.path.expanduser(home))


def prepare():
    root = find()
    os.makedirs(os.path.join(root, "01_recordings", "done"), exist_ok=True)
    os.makedirs(os.path.join(root, "02_outputs"), exist_ok=True)
    env = os.path.join(root, ".env")
    if not os.path.exists(env):
        fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(ENV_TEMPLATE)
    return root


def load_env(root):
    env = {}
    path = os.path.join(root, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:  # Notepad may add a BOM
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def online():
    """True if Gemini answers at all; sandboxed sessions block the domain."""
    for _ in range(2):
        try:
            urllib.request.urlopen(GEMINI, timeout=15).close()
            return True
        except urllib.error.HTTPError:
            return True  # the server answered, so it is reachable
        except OSError:
            pass
    return False


def main(args):
    if args[:1] == ["--open-key"]:
        open_path(os.path.join(prepare(), ".env"), text=True)
        webbrowser.open(KEY_PAGE)
        return
    if args[:1] == ["--open-recordings"]:
        open_path(os.path.join(prepare(), "01_recordings"))
        return
    if args[:1] == ["--deliver"] and len(args) == 2:
        print("DESKTOP_FILE=" + deliver(args[1]))
        return
    if args:
        sys.exit("usage: workspace.py [--open-key | --open-recordings | --deliver <FINAL_DIR>]")
    if not online():
        print("NET=blocked")
        return
    created = not os.path.isdir(os.path.join(find(), "01_recordings"))
    root = prepare()
    key = load_env(root).get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
    print("WORKSPACE=" + root)
    print("RECORDINGS=" + os.path.join(root, "01_recordings"))
    print("ENV_FILE=" + os.path.join(root, ".env"))
    print("CREATED=" + ("yes" if created else "no"))
    print("KEY=" + ("ok" if key else "missing"))


if __name__ == "__main__":
    main(sys.argv[1:])
