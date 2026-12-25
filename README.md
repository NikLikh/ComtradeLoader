# ComtradeLoader

Export monthly or annual [UN Comtrade](https://comtradeplus.un.org/) data to Excel on Windows.

Download `ComtradeLoader.exe` from [Releases](https://github.com/NikLikh/ComtradeLoader/releases/latest)
and paste your [UN Comtrade API key](https://comtrade.un.org/en/api-portal). The key stays in memory.

Choose the reporting countries, trading partners, period and trade flows. Select an HS level
or enter commodity codes separated by commas. The full breakdown includes the second partner,
transport and customs procedure where the reporting country provides them.

Click **Estimate** to review the expected row count, API requests and output path.
Large responses may require extra requests. If you stop the download, the workbook
keeps the rows already received. HS codes are stored as text to preserve leading zeros.

## Run from source

With Python 3.12 or later and [uv](https://docs.astral.sh/uv/):

```powershell
uv sync --locked
uv run comtrade-loader
```

To build `dist/ComtradeLoader.exe`:

```powershell
uv run pyinstaller --onefile --windowed --name ComtradeLoader src/comtrade_loader/main.py
```
