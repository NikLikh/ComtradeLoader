# ComtradeLoader

Desktop application for downloading UN Comtrade international trade data to Excel (`.xlsx`) without coding.

## Features

- Connects to UN Comtrade API v1 using your API key (https://comtrade.un.org/en/api-portal).
- Supports annual and monthly frequencies, HS levels (`TOTAL`, `HS2`, `HS4`, `HS6`), detailed (`plus`) and basic (`classic`) breakdown modes, and filtering by reporters, partners, trade flows, customs procedures, modes of transport, and any subset of available fields.
- Estimates row counts, request counts, and daily token quota (`500` requests/day, `100,000` rows/request) via the `getDA` catalog and asks for confirmation before starting.
- Shows download progress.
- Saves results as `.xlsx` (defaults to the `Downloads` folder, with a save dialog to choose another path) while preserving leading zeros in commodity codes.
- Russian and English UI with live switching (auto-detected from system locale and saved between launches).

## Run and Build

```powershell
uv sync --all-groups
uv run comtrade-loader
uv run pyinstaller --onefile --windowed --name ComtradeLoader src/comtrade_loader/main.py
```
