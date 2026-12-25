import contextlib
import os
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from comtrade_loader.domain.fields import FIELD_BY_NAME
from comtrade_loader.domain.i18n import get_lang, tr
from comtrade_loader.domain.planner import EXCEL_SHEET_LIMIT


def build_output_path(freq: str, date_from: int, date_to: int, directory: Path | None = None) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = directory or Path.home() / "Downloads"
    return folder / f"comtrade_{freq}_{date_from}_{date_to}_{stamp}.xlsx"


class ExcelStreamWriter:
    def __init__(self, path: Path, fields: tuple[str, ...], lang: str | None = None) -> None:
        self.path = path
        self.lang = lang or get_lang()
        self.headers = [f"{FIELD_BY_NAME[name].label_for(self.lang)} ({name})" for name in fields]
        self.wb = Workbook(write_only=True)
        self.sheet_index = 0
        self.sheet_rows = 0
        self.total_rows = 0
        self.ws = self._new_sheet()

    def _new_sheet(self):
        self.sheet_index += 1
        base = tr("sheet_name", self.lang)
        title = base if self.sheet_index == 1 else f"{base}_{self.sheet_index}"
        ws = self.wb.create_sheet(title=title)
        bold = Font(bold=True)
        header_cells = []
        for idx, text in enumerate(self.headers, 1):
            cell = WriteOnlyCell(ws, value=text)
            cell.font = bold
            header_cells.append(cell)
            ws.column_dimensions[get_column_letter(idx)].width = min(38, max(14, len(text) + 3))
        ws.append(header_cells)
        self.sheet_rows = 0
        return ws

    def write_rows(self, rows: list[list[object]]) -> None:
        for row in rows:
            if self.sheet_rows >= EXCEL_SHEET_LIMIT:
                self.ws = self._new_sheet()
            self.ws.append(row)
            self.sheet_rows += 1
            self.total_rows += 1

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".xlsx.part")
        self.wb.save(tmp)
        os.replace(tmp, self.path)
        return self.path

    def close(self) -> None:
        for ws in self.wb.worksheets:
            with contextlib.suppress(Exception):
                ws.close()
        with contextlib.suppress(Exception):
            self.wb.close()
