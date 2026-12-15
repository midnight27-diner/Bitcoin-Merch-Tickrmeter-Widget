# BTC/USD Desktop Widget for Windows 11

A lightweight, frameless, always-on-top desktop widget for Windows 11 that tracks live Bitcoin (`BTC/USD`) prices, displays real-time profit/loss against your entry price, and indicates market performance with a glowing status light bar.

Built with Python, `pywebview` (Microsoft Edge WebView2), and native Win32/WinForms integrations for smooth dragging, multi-monitor DPI awareness, and a native right-click context menu.

---

## ✨ Features

<img width="526" height="181" alt="image1" src="https://github.com/user-attachments/assets/071a3fb2-67eb-4616-9e32-f1d549deef7b" />
<img width="526" height="175" alt="image2" src="https://github.com/user-attachments/assets/05a67bbc-956e-41ee-b0d1-ad31d76d60fd" />

* **Live Multi-Source Price Polling:** Fetches the latest `BTC/USD` price every 8 seconds with automatic failover (`Coinbase` → `Binance` → `CoinGecko`).
* **At-a-Glance Profit Tracking:** Calculates real-time percentage gain or loss based on your custom purchase price.
* **Visual Status Light Bar:**
  * 🟢 **Green Glow (`#4CFF4C`):** Profit $\ge 0\%$
  * 🔴 **Red Glow (`#FF4D6D`):** Profit $< 0\%$
* **Native Windows 11 Feel:**
  * Frameless, borderless window design (`#1A1A1A` BTC badge + `#EFEFEF` data panel).
  * Smooth hardware-native window dragging (`WM_NCLBUTTONDOWN`).
  * DPI-aware multi-monitor coordinate memory—automatically restores its exact screen position on launch.
  * Native WinForms right-click context menu.
* **Silent Background Launch:** Runs cleanly without a lingering Command Prompt window via `pythonw.exe`.

---

## 📁 Project Structure

```text
BTC widget/
├── app.py              # Main Python host (WebView2 window, Win32 drag, WinForms menu, API polling)
├── ui/
│   └── index.html      # Widget frontend layout, styling, status indicator, and inline editor
├── config.json         # Persistent user settings (purchase price, window coordinates, refresh rate)
├── requirements.txt    # Python dependencies (pywebview >= 5.0)
└── start_widget.bat    # Silent launcher script using .venv\Scripts\pythonw.exe
```

---

## 🛠️ Prerequisites & Installation

### 1. System Requirements
* **OS:** Windows 11 (or Windows 10 with Microsoft Edge WebView2 Runtime installed)
* **Python:** Python 3.10+ (tested on Python 3.12.10)

### 2. Setup Instructions
Open PowerShell or Command Prompt in the project directory (`e:\BTC widget`) and run:

```powershell
# 1. Create a local virtual environment
python -m venv .venv

# 2. Activate the virtual environment
.\.venv\Scripts\activate

# 3. Install required dependencies
pip install -r requirements.txt
```

---

## 🚀 How to Run

### Standard Launch (Recommended)
Double-click **`start_widget.bat`** in File Explorer. This launches `app.py` silently using `pythonw.exe` so no terminal window stays open in your taskbar.

### Launch via Terminal (For Debugging)
If you want to view console logs or API fallback messages:

```powershell
.\.venv\Scripts\python.exe app.py
```

---

## 🎮 Controls & Usage

| Action | How to Trigger |
| :--- | :--- |
| **Move Widget** | **Click and drag** anywhere on the widget surface. Its new `(x, y)` coordinates are automatically saved to `config.json`. |
| **Set Purchase Price** | Any of the following:<br>• **Click** directly on the `Profit: ...%` text<br>• **Double-click** anywhere on the widget<br>• **Right-click** → `Set Purchase Price...` |
| **Save / Cancel Price Edit** | Press `Enter` to save your new entry price, or `Escape` to cancel. |
| **Open Context Menu** | **Right-click** anywhere on the widget. |

### Right-Click Menu Options
* **Set Purchase Price...** — Opens the inline overlay to update your BTC buy-in price (`$`).
* **Refresh Price Now** — Immediately triggers an out-of-cycle price fetch from the API providers.
* **Always on Top** — Toggles whether the widget floats above all other open windows.
* **Reset Position** — Moves the widget back to its default top-right screen position (useful if you disconnect an external monitor).
* **Close / Exit** — Saves your current state and cleanly terminates the widget process.

---

## ⚙️ Configuration (`config.json`)

The widget automatically creates and updates `config.json` in the root folder. You can also edit it manually while the widget is closed:

```json
{
  "purchase_price": 30825.00,
  "always_on_top": true,
  "x": 1322,
  "y": 24,
  "refresh_interval": 8
}
```

* **`purchase_price`** *(float)*: Your average BTC purchase price in USD used to calculate `Profit: %`.
* **`always_on_top`** *(bool)*: Keeps the widget pinned above other windows when `true`.
* **`x` / `y`** *(int)*: Saved screen coordinates (top-left corner of the widget).
* **`refresh_interval`** *(int)*: Polling frequency in seconds (default: `8`).

---

## 💡 Optional: Run Automatically at Windows Startup

To have the widget launch automatically whenever you log into Windows:

1. Right-click **`start_widget.bat`** and select **Create shortcut**.
2. Press `Win + R`, type `shell:startup`, and press **Enter**.
3. Move the newly created shortcut into the Startup folder that opens.
