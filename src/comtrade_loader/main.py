import sys

from comtrade_loader.ui.app import ComtradeApp


def main() -> None:
    if "--check" in sys.argv:
        app = ComtradeApp(auto_load=False)
        app.withdraw()
        app.update_idletasks()
        app.destroy()
        return
    ComtradeApp().mainloop()


if __name__ == "__main__":
    main()
