"""py2app build for the Squads DB Editor native app.

Self-contained: bundles its own Python so the macOS Full Disk Access grant stays
scoped to just this app (not the system Python). Keeps every editor feature:
DB read, local Squads page, automatic backups, Publish to Live (git, via SQUADS_REPO).

Build:   cd tools && /usr/bin/python3 setup_app.py py2app
Output:  tools/dist/Squads Editor.app
"""
from setuptools import setup

APP = ["squads_app.py"]

OPTIONS = {
    "argv_emulation": False,
    "packages": ["webview"],
    "excludes": ["openpyxl", "xlsxwriter"],
    "includes": [
        "squads_editor",
        "webview.platforms.cocoa",
        "bottle", "proxy_tools",
        "objc", "Foundation", "AppKit", "WebKit", "Quartz",
    ],
    "plist": {
        "CFBundleName": "Squads Editor",
        "CFBundleDisplayName": "Squads Editor",
        "CFBundleIdentifier": "local.rneves.squads-editor",
        "CFBundleShortVersionString": "1.1",
        "CFBundleVersion": "1.1",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "10.13",
        # Finder-launched apps inherit no shell locale -> Python's default file
        # encoding falls back to ASCII and open(...,"w") on accented names dies.
        # Force UTF-8 mode so every open() defaults to utf-8.
        "LSEnvironment": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "LANG": "en_US.UTF-8"},
    },
}

setup(
    app=APP,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
