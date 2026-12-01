"""Writable local data directory for source and installed Windows builds."""
from pathlib import Path
import os
import sys


def data_dir():
    if getattr(sys, "frozen", False):
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DeepVision"
    else:
        root = Path(__file__).resolve().parent
    root.mkdir(parents=True, exist_ok=True)
    return root
