"""Builds Cribe.app with py2app. Use `make app`, not this file directly."""

import sys
from pathlib import Path

from setuptools import setup

# Cribe is installed in the virtual environment as a link to src/. py2app has to
# see the real folder to take the package with its data files and the helper.
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

PLIST = {
    "CFBundleName": "Cribe",
    "CFBundleDisplayName": "Cribe",
    "CFBundleIdentifier": "io.github.nikssolutions.cribe",
    "CFBundleShortVersionString": "0.1.0",
    "LSMinimumSystemVersion": "15.0",
    # A menu bar app: no Dock icon for the recorder itself.
    "LSUIElement": True,
    # macOS shows these when it asks for the permissions.
    "NSMicrophoneUsageDescription": "Cribe records your microphone to transcribe your meetings.",
    "NSAudioCaptureUsageDescription": "Cribe records the call's audio to transcribe your meetings.",
    "NSCalendarsFullAccessUsageDescription": (
        "Cribe takes the title and the invitees of the meeting under way from your calendar."
    ),
}

setup(
    name="Cribe",
    # Not "Cribe.py": where upper and lower case are the same, that name would hide
    # the package `cribe`. The app gets its name from CFBundleName.
    app=["start_cribe.py"],
    options={
        "py2app": {
            "iconfile": "Cribe.icns",
            "plist": PLIST,
            # Whole packages, outside the zip: they carry data files and native code.
            "packages": ["cribe", "rumps", "webview", "sherpa_onnx", "numpy"],
        }
    },
)
