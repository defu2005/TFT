"""Double-click to open the local TFT Coach operator."""
from pathlib import Path
import os
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "tools" / "windows-coach"))
    try:
        from operator_ui import main
        main()
    except Exception as error:
        if os.name != "nt":
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"Không mở được TFT Coach.\n{error}", "TFT Coach", 0x10)
