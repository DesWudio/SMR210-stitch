#!/usr/bin/env python3
"""Launch the Gear 360 panorama converter GUI."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gear360_stitch.gui import StitchGUI, main

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        import tkinter as tk

        root = tk.Tk()
        app = StitchGUI(root)
        root.update_idletasks()
        print(f"GUI self-test OK: {len(root.winfo_children())} top-level widgets")
        root.destroy()
    else:
        main()
