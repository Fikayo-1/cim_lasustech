"""Entry point for cPanel "Setup Python App" (Phusion Passenger) hosting."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("CIM_ENV", "production")

from app import app as application  # noqa: E402,F401
