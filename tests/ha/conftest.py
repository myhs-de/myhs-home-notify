"""Tests with a real Home Assistant core."""
import habluetooth.util

# Import the repository's package first; otherwise the empty one of the test harness wins.
import custom_components  # noqa: F401

# Missing in some habluetooth releases although the Bluetooth integration imports it.
if not hasattr(habluetooth.util, "recover_adapter"):
    habluetooth.util.recover_adapter = None
