#!/usr/bin/env python3
"""Find (and prepare) the user's Meeting Agent folder.

The plugin itself is replaced on every update, so recordings, reports and the
Gemini key live outside it: in the current folder if it already holds
01_recordings, else in $MEETING_AGENT_HOME or ~/Documents/Meeting Agent.

Run directly to check the connection and create the folder: prints NET=blocked
and stops if Gemini is unreachable, else WORKSPACE=... and KEY=ok|missing.
"""
import os
import sys
import urllib.error
import urllib.request

GEMINI = "https://generativelanguage.googleapis.com/"

ENV_TEMPLATE = """# مفتاح Gemini: الصقه بعد علامة = بدون مسافات، واحفظ الملف
GEMINI_API_KEY=

# المودل
GEMINI_MODEL=gemini-3.6-flash
"""


def find():
    cwd = os.getcwd()
    if os.path.isdir(os.path.join(cwd, "01_recordings")):
        return cwd
    home = os.environ.get("MEETING_AGENT_HOME") or "~/Documents/Meeting Agent"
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
        with open(path, encoding="utf-8") as f:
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


if __name__ == "__main__":
    if not online():
        print("NET=blocked")
        sys.exit(0)
    root = prepare()
    key = load_env(root).get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
    print("WORKSPACE=" + root)
    print("KEY=" + ("ok" if key else "missing"))
