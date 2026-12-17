import contextlib
import ctypes
import os
import sys

from comtrade_loader.ui.app import ComtradeApp


def _enable_dpi_awareness() -> None:
    if os.name == "nt":
        with contextlib.suppress(Exception):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)


def main() -> None:
    _enable_dpi_awareness()
    if "--check" in sys.argv:
        app = ComtradeApp(auto_load=False)
        app.withdraw()
        app.update_idletasks()
        app.destroy()
        return
    ComtradeApp().mainloop()


if __name__ == "__main__":
    main()
