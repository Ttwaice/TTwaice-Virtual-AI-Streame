"""Де лежать файли програми. У звичайному запуску це папка з кодом, у зібраному exe (PyInstaller) — папка з exe,
щоб config.json, runtime.json, logs/, models/ і web/ завжди були поруч із програмою, а не у тимчасовій папці."""
import os
import sys

FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else os.path.dirname(os.path.abspath(__file__))
