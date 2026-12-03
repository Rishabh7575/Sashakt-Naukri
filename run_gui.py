import sys
from pathlib import Path

# Add app to path so it can find utils, main, etc. just like python -m app.main does
sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

import gui

if __name__ == "__main__":
    app = gui.HRAutomationApp()
    app.mainloop()
