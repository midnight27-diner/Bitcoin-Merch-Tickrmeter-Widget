from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import webview

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
UI_PATH = BASE_DIR / "ui" / "index.html"

WIDGET_WIDTH = 360
WIDGET_HEIGHT = 120
DEFAULT_REFRESH_INTERVAL = 8

WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2

DEFAULT_CONFIG: dict[str, Any] = {
    "purchase_price": None,
    "always_on_top": True,
    "x": None,
    "y": None,
    "refresh_interval": DEFAULT_REFRESH_INTERVAL,
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("btc_widget")


def load_config() -> dict[str, Any]:
    """Load persisted widget configuration, creating defaults if missing."""
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                config.update(loaded)
        except Exception as exc:
            logger.warning("Failed to read config.json, using defaults: %s", exc)
    else:
        save_config(config)
    return config


def save_config(config: dict[str, Any]) -> None:
    """Atomically write widget configuration to config.json."""
    tmp_path = CONFIG_PATH.with_suffix(".tmp")
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2)
            fh.write("\n")
        os.replace(tmp_path, CONFIG_PATH)
    except Exception as exc:
        logger.error("Failed to save config.json: %s", exc)


def _fetch_json(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "BTCWidget/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_btc_usd_price() -> tuple[float, str]:
    """Fetch live BTC/USD spot price using a multi-provider fallback chain."""
    providers = [
        (
            "Coinbase",
            "https://api.coinbase.com/v2/prices/BTC-USD/spot",
            lambda data: float(data["data"]["amount"]),
        ),
        (
            "Binance",
            "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT",
            lambda data: float(data["price"]),
        ),
        (
            "CoinGecko",
            "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
            lambda data: float(data["bitcoin"]["usd"]),
        ),
    ]
    errors: list[str] = []
    for name, url, parser in providers:
        try:
            payload = _fetch_json(url)
            price = parser(payload)
            if price > 0:
                return price, name
        except (urllib.error.URLError, KeyError, ValueError, TypeError, TimeoutError) as exc:
            errors.append(f"{name}: {exc}")
    raise RuntimeError("All price providers failed: " + "; ".join(errors))


def default_position() -> tuple[int, int]:
    """Return top-right logical coordinates on the primary display."""
    screens = webview.screens
    if not screens:
        return 40, 40
    primary = screens[0]
    scale = getattr(primary, "scale", 1.0) or 1.0
    logical_right = int((primary.x + primary.width) / scale)
    logical_top = int(primary.y / scale)
    return max(0, logical_right - WIDGET_WIDTH - 24), logical_top + 24


def resolve_initial_position(x: Any, y: Any) -> tuple[int, int]:
    """Validate saved logical coordinates against currently attached displays."""
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        ix, iy = int(x), int(y)
        cx = ix + WIDGET_WIDTH // 2
        cy = iy + WIDGET_HEIGHT // 2
        for screen in webview.screens:
            scale = getattr(screen, "scale", 1.0) or 1.0
            left = int(screen.x / scale)
            top = int(screen.y / scale)
            right = int((screen.x + screen.width) / scale)
            bottom = int((screen.y + screen.height) / scale)
            if left <= cx <= right and top <= cy <= bottom:
                return ix, iy
    return default_position()


class WidgetController:
    """Bridge between the pywebview UI, WinForms native window, and price feed."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._lock = threading.Lock()
        self._config = config
        self._window: webview.Window | None = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._price: float | None = None
        self._source: str = ""
        self._status: str = "loading"
        self._save_pos_timer: threading.Timer | None = None
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            user32.ReleaseCapture.argtypes = []
            user32.ReleaseCapture.restype = wintypes.BOOL
            user32.SendMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            user32.SendMessageW.restype = ctypes.c_ssize_t
            self._user32 = user32
        else:
            self._user32 = None

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "price": self._price,
                "purchase_price": self._config.get("purchase_price"),
                "always_on_top": bool(self._config.get("always_on_top", True)),
                "status": self._status,
                "source": self._source,
            }

    def push_state_to_ui(self) -> None:
        window = self._window
        if window is None:
            return
        payload = json.dumps(self.snapshot())
        try:
            window.evaluate_js(f"window.applyState && window.applyState({payload});")
        except Exception:
            pass

    def _run_on_ui_thread(self, fn: Any) -> None:
        window = self._window
        if window is None or window.native is None:
            return
        form = window.native
        try:
            if getattr(form, "InvokeRequired", False):
                from System import Action

                form.Invoke(Action(fn))
            else:
                fn()
        except Exception as exc:
            logger.debug("UI thread invoke failed: %s", exc)

    # ---- JS API methods ----

    def get_state(self) -> dict[str, Any]:
        return self.snapshot()

    def set_purchase_price(self, value: float | None) -> dict[str, Any]:
        with self._lock:
            if value is None:
                self._config["purchase_price"] = None
            else:
                parsed = float(value)
                if parsed > 0:
                    self._config["purchase_price"] = round(parsed, 2)
            save_config(self._config)
        return self.snapshot()

    def start_drag(self) -> None:
        if sys.platform != "win32" or self._user32 is None:
            return

        def _drag() -> None:
            window = self._window
            if window is None or window.native is None:
                return
            hwnd = window.native.Handle.ToInt64()
            self._user32.ReleaseCapture()
            self._user32.SendMessageW(
                wintypes.HWND(hwnd),
                WM_NCLBUTTONDOWN,
                HTCAPTION,
                0,
            )

        self._run_on_ui_thread(_drag)

    def show_context_menu(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        if sys.platform != "win32":
            return

        def _open_menu() -> None:
            import System.Windows.Forms as WinForms

            window = self._window
            if window is None or window.native is None:
                return
            form = window.native

            menu = WinForms.ContextMenuStrip()

            def _async(fn: Any) -> Any:
                return lambda _s, _e: threading.Thread(target=fn, daemon=True).start()

            edit_item = WinForms.ToolStripMenuItem("Set Purchase Price...")
            edit_item.Click += _async(self._open_purchase_editor)
            menu.Items.Add(edit_item)

            refresh_item = WinForms.ToolStripMenuItem("Refresh Price Now")
            refresh_item.Click += _async(self.refresh_now)
            menu.Items.Add(refresh_item)

            menu.Items.Add(WinForms.ToolStripSeparator())

            top_item = WinForms.ToolStripMenuItem("Always on Top")
            top_item.Checked = bool(self._config.get("always_on_top", True))
            top_item.Click += _async(self.toggle_always_on_top)
            menu.Items.Add(top_item)

            reset_item = WinForms.ToolStripMenuItem("Reset Position")
            reset_item.Click += _async(self.reset_position)
            menu.Items.Add(reset_item)

            menu.Items.Add(WinForms.ToolStripSeparator())

            exit_item = WinForms.ToolStripMenuItem("Close / Exit")
            exit_item.Click += _async(self.exit_app)
            menu.Items.Add(exit_item)

            menu.Show(WinForms.Cursor.Position)

        self._run_on_ui_thread(_open_menu)

    # ---- Actions ----

    def _open_purchase_editor(self) -> None:
        window = self._window
        if window is None:
            return
        try:
            window.evaluate_js("window.openPurchaseEditor && window.openPurchaseEditor();")
        except Exception:
            pass

    def refresh_now(self) -> None:
        self._wake_event.set()

    def toggle_always_on_top(self) -> None:
        with self._lock:
            new_state = not bool(self._config.get("always_on_top", True))
            self._config["always_on_top"] = new_state
            save_config(self._config)

        def _apply() -> None:
            if self._window is not None:
                self._window.on_top = new_state
                if self._window.native is not None:
                    self._window.native.TopMost = new_state

        self._run_on_ui_thread(_apply)

    def reset_position(self) -> None:
        x, y = default_position()
        with self._lock:
            self._config["x"] = x
            self._config["y"] = y
            save_config(self._config)
        if self._window is not None:
            self._window.move(x, y)

    def on_window_moved(self, x: int, y: int) -> None:
        with self._lock:
            self._config["x"] = int(x)
            self._config["y"] = int(y)
            if self._save_pos_timer is not None:
                self._save_pos_timer.cancel()
            timer = threading.Timer(0.35, self._persist_config)
            timer.daemon = True
            timer.start()
            self._save_pos_timer = timer

    def _persist_config(self) -> None:
        with self._lock:
            save_config(self._config)

    def exit_app(self) -> None:
        self.stop()
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        with self._lock:
            if self._save_pos_timer is not None:
                self._save_pos_timer.cancel()
                self._save_pos_timer = None
            save_config(self._config)

    # ---- Background price polling ----

    def start_price_loop(self) -> None:
        thread = threading.Thread(target=self._price_loop, daemon=True)
        thread.start()

    def _price_loop(self) -> None:
        interval = max(5, int(self._config.get("refresh_interval") or DEFAULT_REFRESH_INTERVAL))
        while not self._stop_event.is_set():
            try:
                price, source = fetch_btc_usd_price()
                with self._lock:
                    self._price = price
                    self._source = source
                    self._status = "live"
            except Exception as exc:
                logger.warning("Price fetch failed: %s", exc)
                with self._lock:
                    self._status = "stale" if self._price is not None else "error"

            self.push_state_to_ui()
            self._wake_event.wait(timeout=interval)
            self._wake_event.clear()


def _configure_native_window(controller: WidgetController, window: webview.Window) -> None:
    """Keep the floating widget sleek using Win32 WS_EX_TOOLWINDOW without recreating the handle."""
    if sys.platform != "win32" or window.native is None:
        return

    def _apply_style() -> None:
        try:
            hwnd = window.native.Handle.ToInt64()
            GWL_EXSTYLE = -20
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_APPWINDOW = 0x00040000
            user32 = ctypes.windll.user32
            ex_style = user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE)
            new_style = (ex_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            user32.SetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE, new_style)
        except Exception as exc:
            logger.debug("Could not apply toolwindow style: %s", exc)

    controller._run_on_ui_thread(_apply_style)


def main() -> None:
    if not UI_PATH.exists():
        raise FileNotFoundError(f"Missing UI file: {UI_PATH}")

    config = load_config()
    x, y = resolve_initial_position(config.get("x"), config.get("y"))
    config["x"] = x
    config["y"] = y
    save_config(config)

    controller = WidgetController(config)

    window = webview.create_window(
        title="BTC Widget",
        url=UI_PATH.as_uri(),
        js_api=controller,
        width=WIDGET_WIDTH,
        height=WIDGET_HEIGHT,
        min_size=(WIDGET_WIDTH, WIDGET_HEIGHT),
        x=x,
        y=y,
        resizable=False,
        frameless=True,
        easy_drag=False,
        shadow=True,
        on_top=bool(config.get("always_on_top", True)),
        background_color="#1A1A1A",
        text_select=False,
    )
    if window is None:
        raise RuntimeError("Failed to create pywebview window")

    controller.attach_window(window)
    window.events.moved += controller.on_window_moved
    window.events.closed += controller.stop

    def on_started() -> None:
        _configure_native_window(controller, window)
        controller.start_price_loop()

    webview.start(on_started, gui="edgechromium")


if __name__ == "__main__":
    main()
