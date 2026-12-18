import http.client
import urllib.error
from email.message import Message
from pathlib import Path

import openpyxl
import pytest

from comtrade_loader.domain import fields, i18n, planner
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.infra import excel_writer
from comtrade_loader.ui.app import ComtradeApp


def test_fields_conversion_and_descriptions() -> None:
    assert fields.convert_cell("010121", "text") == "010121"
    assert fields.convert_cell("42.0", "int") == 42
    assert fields.convert_cell("bad", "int") == "bad"
    assert fields.convert_cell("12.5", "float") == 12.5
    assert fields.convert_cell("bad", "float") == "bad"
    assert fields.convert_cell("true", "bool") is True
    assert fields.convert_cell("", "float") is None
    assert fields.needs_descriptions(("period", "cmdDesc")) is True
    assert fields.needs_descriptions(("period", "cmdCode", "primaryValue")) is False


def test_planner_validation_periods_plan_and_split() -> None:
    assert planner.validate_token("") is not None
    assert planner.validate_token("not-hex") is not None
    assert planner.validate_token("a" * 32) is None
    assert planner.expand_periods("A", 2022, 2024) == [2022, 2023, 2024]
    assert planner.expand_periods("M", 202311, 202402) == [202311, 202312, 202401, 202402]
    assert planner.format_duration(45, "ru") == "45 с"
    assert planner.format_duration(125, "ru") == "2 мин 05 с"
    assert planner.format_duration(45, "en") == "45 s"
    assert planner.format_duration(125, "en") == "2 min 05 s"

    cfg = planner.QueryConfig(
        freq="M", date_from=202401, date_to=202401, hs_level="AG6", custom_codes=(),
        breakdown="plus", reporters=("276",), partners=(), flows=(), mots=(), customs=(),
        fields=fields.DEFAULT_FIELDS,
    )
    assert planner.validate_config(cfg, "a" * 32) is None
    refs = {"partners": ("0", "156", "276", "842"), "flows": ("M", "X"), "mots": ("0", "1"), "customs": ("C00", "C01")}
    ds = [planner.DatasetInfo("276", 202401, "H6", 300_000, has_mot=True)]
    plan = planner.build_plan(ds, cfg, refs)
    assert plan.datasets == 1 and plan.est_requests >= 2 and not plan.exceeds_daily_limit

    job = planner.FetchJob("276", 202401, "H6", "010121,010129", "plus", partners=("0", "156"), flows=("M", "X"))
    c1 = planner.split_job(job, refs)
    assert [c.partners for c in c1] == [("0",), ("156",)]
    c2 = planner.split_job(c1[0], refs)
    assert [c.flows for c in c2] == [("M",), ("X",)]
    leaf = planner.FetchJob("276", 202401, "H6", "010121,010129", "classic", partners=("0",), flows=("M",))
    assert [c.cmd_code for c in planner.split_job(leaf, refs)] == ["010121", "010129"]


def test_api_csv_validation_retries_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    i18n.set_lang("ru")
    hdr_csv = Message()
    hdr_csv["Content-Type"] = "text/csv; charset=utf-8"
    body = b"period,cmdCode,primaryValue\n202401,010121,1500.5\n"
    rows = api.parse_csv_rows(body, ("period", "cmdCode", "primaryValue"), hdr_csv)
    assert rows == [["202401", "010121", 1500.5]]

    hdr_html = Message()
    hdr_html["Content-Type"] = "text/html"
    with pytest.raises(RuntimeError, match="формат"):
        api.parse_csv_rows(b"<html>err</html>\n", ("period",), hdr_html)
    with pytest.raises(RuntimeError, match="Обрыв"):
        api.parse_csv_rows(b"period\n202401", ("period",), hdr_csv)

    calls = {"n": 0}

    class _OkResp:
        headers = Message()
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def read(self) -> bytes: return b"ok"

    def _fake_open(_req, timeout=60.0):
        calls["n"] += 1
        if calls["n"] == 1:
            raise http.client.IncompleteRead(b"part")
        return _OkResp()

    monkeypatch.setattr(api.urllib.request, "urlopen", _fake_open)
    monkeypatch.setattr(api.time, "sleep", lambda _s: None)
    _, got = api._request_bytes("test")
    assert got == b"ok" and calls["n"] == 2
    assert "UN Comtrade" in api.format_user_error(urllib.error.URLError("boom"))
    assert "Excel" in api.format_user_error(PermissionError("locked"))


def test_excel_writer_leading_zeros_and_sheet_rollover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(excel_writer, "EXCEL_SHEET_LIMIT", 2)
    out = tmp_path / "sample.xlsx"
    w = excel_writer.ExcelStreamWriter(out, ("cmdCode", "primaryValue"), lang="ru")
    w.write_rows([["010121", 10.5], ["020230", 20.0], ["030340", 30.0]])
    saved = w.save()
    assert saved == out and out.is_file() and w.total_rows == 3

    wb = openpyxl.load_workbook(out, read_only=True)
    assert wb.sheetnames == ["Данные", "Данные_2"]
    sheet1 = list(wb["Данные"].iter_rows(values_only=True))
    assert sheet1[1] == ("010121", 10.5) and isinstance(sheet1[1][0], str)
    wb.close()

    out_en = tmp_path / "sample_en.xlsx"
    w_en = excel_writer.ExcelStreamWriter(out_en, ("cmdCode", "primaryValue"), lang="en")
    w_en.write_rows([["010121", 10.5], ["020230", 20.0], ["030340", 30.0]])
    w_en.save()
    wb_en = openpyxl.load_workbook(out_en, read_only=True)
    assert wb_en.sheetnames == ["Data", "Data_2"]
    rows_en = list(wb_en["Data"].iter_rows(values_only=True))
    assert rows_en[0] == ("Commodity code (HS) (cmdCode)", "Value (USD) (primaryValue)")
    wb_en.close()

    w_empty = excel_writer.ExcelStreamWriter(tmp_path / "empty.xlsx", ("cmdCode",))
    w_empty.close()


def test_i18n_keys_and_live_ui_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    assert set(i18n.RU) == set(i18n.EN)
    assert all(f.label and f.label_en for f in fields.FIELDS)
    assert "32 hex" in (planner.validate_token("bad", "en") or "")
    assert "Excel" in api.format_user_error(PermissionError("locked"), "en")

    monkeypatch.setattr(api, "save_lang_pref", lambda _lang: None)
    app = ComtradeApp(auto_load=False, lang="ru")
    app.withdraw()
    try:
        assert "Выгрузка" in app.title()
        app.gran_var.set(i18n.tr("gran_AG4", "ru"))
        app.lang_var.set("en")
        app._on_lang_change()
        assert "Excel Data Downloader" in app.title()
        assert app.gran_var.get() == i18n.tr("gran_AG4", "en")
        assert app.run_btn.cget("text") == "Estimate & Download"
        assert app.part_list.clear_btn.cget("text") == "Clear"
        assert app.fields_panel.field_checks[0][1].cget("text") == "Period (period)"
        app.lang_var.set("ru")
        app._on_lang_change()
        assert app.gran_var.get() == i18n.tr("gran_AG4", "ru")
    finally:
        app.destroy()
        i18n.set_lang("ru")


def test_ui_disabled_partner_list_populates_and_filters() -> None:
    app = ComtradeApp(auto_load=False)
    app.withdraw()
    try:
        app.part_list.set_items([("0", "World (0)"), ("643", "Russia (RUS)"), ("156", "China (CHN)")])
        assert app.part_list.listbox.size() == 3
        app.part_list.set_enabled(True)
        assert app.part_list.listbox.size() == 3
        app.part_list.search_var.set("rus")
        assert app.part_list.listbox.size() == 1
        app.custom_codes_var.set("010121")
        assert str(app.gran_box.cget("state")) == "disabled"
        app.custom_codes_var.set("")
        assert str(app.gran_box.cget("state")) == "readonly"
    finally:
        app.destroy()


def test_progress_worker_never_hangs_and_saves_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import queue
    import threading

    from comtrade_loader.ui.progress import ProgressDialog

    calls = {"n": 0}

    def _fetch(job, _tok, _f, _freq):
        calls["n"] += 1
        if calls["n"] == 1:
            return [["202401", "010121", 100.0]]
        raise ValueError("unexpected crash")

    monkeypatch.setattr(api, "fetch_job_rows", _fetch)
    monkeypatch.setattr(api, "MIN_INTERVAL", 0.0)
    dlg = object.__new__(ProgressDialog)
    dlg.cfg = planner.QueryConfig(
        "M", 202401, 202402, "AG6", (), "classic", ("276",), (), (), (), (), ("period", "cmdCode", "primaryValue")
    )
    j1 = planner.FetchJob("276", 202401, "H6", "AG6", "classic")
    j2 = planner.FetchJob("276", 202402, "H6", "AG6", "classic")
    dlg.plan = planner.PlanEstimate(2, 10, 10, 2, False, 1, [j1, j2])
    dlg.token, dlg.split_refs, dlg.output_path = "a" * 32, {}, tmp_path / "partial.xlsx"
    dlg.stop_event, dlg.events = threading.Event(), queue.Queue()
    ProgressDialog._run_worker(dlg)

    events = []
    while not dlg.events.empty():
        events.append(dlg.events.get_nowait())
    done = [payload for kind, payload in events if kind == "done"]
    assert len(done) == 1
    total_rows, saved_path, stop_note = done[0]
    assert total_rows == 1 and saved_path == tmp_path / "partial.xlsx" and saved_path.is_file() and stop_note
