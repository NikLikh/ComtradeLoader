import http.client
import urllib.error
import urllib.response
from contextlib import closing
from dataclasses import replace
from email.message import Message
from io import BytesIO
from queue import SimpleQueue
from string import Formatter
from threading import Event
from unittest.mock import Mock

import openpyxl
import pytest

from comtrade_loader.domain import fields, i18n, planner
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.infra import excel_writer
from comtrade_loader.ui.app import ComtradeApp
from comtrade_loader.ui.progress import download


def test_fields_conversion_and_descriptions():
    assert fields.convert_cell("010121", "text") == "010121"
    assert fields.convert_cell("42.0", "int") == 42
    assert fields.convert_cell("bad", "int") == "bad"
    assert fields.convert_cell("12.5", "float") == 12.5
    assert fields.convert_cell("bad", "float") == "bad"
    assert fields.convert_cell("true", "bool") is True
    assert fields.convert_cell("", "float") is None
    assert fields.needs_descriptions(("period", "cmdDesc"))
    assert not fields.needs_descriptions(("period", "cmdCode", "primaryValue"))


def test_api_key():
    assert planner.validate_token("") is not None
    assert planner.validate_token("not-hex") is not None
    assert planner.validate_token("a" * 32) is None


def test_periods_cross_year_boundary():
    assert planner.expand_periods("A", 2022, 2024) == [2022, 2023, 2024]
    assert planner.expand_periods("M", 202311, 202402) == [202311, 202312, 202401, 202402]


def test_duration_labels():
    assert planner.format_duration(45, "ru") == "45 с"
    assert planner.format_duration(125, "ru") == "2 мин 05 с"
    assert planner.format_duration(45, "en") == "45 s"
    assert planner.format_duration(125, "en") == "2 min 05 s"


@pytest.fixture
def query():
    return planner.QueryConfig(
        freq="M", date_from=202401, date_to=202401, hs_level="AG6", custom_codes=(),
        breakdown="plus", reporters=("276",), partners=(), flows=(), mots=(), customs=(),
        fields=fields.DEFAULT_FIELDS,
    )


def test_plan_groups_partners_and_separates_world(query):
    assert planner.validate_config(query, "a" * 32) is None
    refs = {"partners": ("0", "156", "276", "842")}
    ds = [planner.DatasetInfo("276", 202401, "H6", 300_000, has_mot=True)]
    plan = planner.build_plan(ds, query, refs)
    assert plan.datasets == 1
    assert plan.est_requests == 3
    assert not plan.exceeds_daily_limit
    assert [job.partners for job in plan.jobs] == [("0",), ("156", "276"), ("842",)]


def test_split_preserves_other_filters():
    refs = {"flows": ("M", "X"), "mots": ("0", "1")}

    job = planner.FetchJob("276", 202401, "H6", "010121,010129", "plus", partners=("0", "156"), flows=("M", "X"))
    world, china = planner.split_job(job, refs)
    assert world.partners == ("0",)
    assert china.partners == ("156",)
    imports, exports = planner.split_job(world, refs)
    assert imports.flows == ("M",)
    assert exports.flows == ("X",)
    assert imports.partners == world.partners
    assert [part.mots for part in planner.split_job(exports, refs)] == [("0",), ("1",)]
    leaf = planner.FetchJob("276", 202401, "H6", "010121,010129", "classic", partners=("0",), flows=("M",))
    assert [c.cmd_code for c in planner.split_job(leaf, refs)] == ["010121", "010129"]


def test_csv_preserves_hs_codes_and_rejects_broken_responses(monkeypatch):
    monkeypatch.setattr(i18n, "_CURRENT_LANG", "ru")
    hdr_csv = Message()
    hdr_csv["Content-Type"] = "text/csv; charset=utf-8"
    body = b"period,cmdCode,primaryValue\n202401,010121,1500.5\n"
    rows = api.parse_csv_rows(body, ("period", "cmdCode", "primaryValue"), hdr_csv)
    assert rows == [["202401", "010121", 1500.5]]

    hdr_html = Message()
    hdr_html["Content-Type"] = "text/html"
    with pytest.raises(RuntimeError, match="CSV"):
        api.parse_csv_rows(b"<html>err</html>\n", ("period",), hdr_html)
    with pytest.raises(RuntimeError, match="прервалась"):
        api.parse_csv_rows(b"period\n202401", ("period",), hdr_csv)

    monkeypatch.setattr(api, "MAX_RECORDS", 1)
    with pytest.raises(api.TooManyRecordsError):
        api.parse_csv_rows(body, ("period",), hdr_csv)


def test_retry_after_incomplete_read(monkeypatch):
    response = urllib.response.addinfourl(BytesIO(b"ok"), Message(), "https://comtradeapi.un.org/")
    request = Mock(side_effect=[http.client.IncompleteRead(b"part"), response])
    monkeypatch.setattr(api.urllib.request, "urlopen", request)
    monkeypatch.setattr(api.time, "sleep", lambda _s: None)
    _, body = api._request_bytes("test")
    assert body == b"ok"
    assert request.call_count == 2


def test_error_messages():
    assert "UN Comtrade" in api.format_user_error(urllib.error.URLError("timeout"))
    assert "Excel" in api.format_user_error(PermissionError("locked"))
    assert "32" in (planner.validate_token("bad", "en") or "")
    assert "Excel" in api.format_user_error(PermissionError("locked"), "en")


@pytest.mark.parametrize("lang,sheet", [("ru", "Данные"), ("en", "Data")])
def test_excel_writer_leading_zeros_and_sheet_rollover(tmp_path, monkeypatch, lang, sheet):
    monkeypatch.setattr(excel_writer, "EXCEL_SHEET_LIMIT", 2)
    path = tmp_path / "trade.xlsx"
    writer = excel_writer.ExcelStreamWriter(path, ("cmdCode", "primaryValue"), lang=lang)
    writer.write_rows([["010121", 10.5], ["020230", 20.0], ["030340", 30.0]])
    assert writer.save() == path
    assert writer.total_rows == 3
    with closing(openpyxl.load_workbook(path, read_only=True)) as book:
        assert book.sheetnames == [sheet, sheet + "_2"]
        assert book[sheet]["A1"].font.bold
        first = list(book[sheet].values)
        assert first[1] == ("010121", 10.5)
        assert list(book[sheet + "_2"].values) == [first[0], ("030340", 30)]
        if lang == "en":
            assert first[0] == ("Commodity code (HS) (cmdCode)", "Value (USD) (primaryValue)")


def test_translation_placeholders():
    def placeholders(text):
        return {key for _, key, _, _ in Formatter().parse(text) if key}

    for key, (ru, en) in i18n.TEXTS.items():
        assert placeholders(ru) == placeholders(en), key
    assert all(f.label and f.label_en for f in fields.FIELDS)


@pytest.fixture(scope="module")
def app():
    window = ComtradeApp(auto_load=False, lang="ru")
    window.withdraw()
    yield window
    window.destroy()
    i18n.set_lang("ru")


def test_language_switch_keeps_hs_level(app, monkeypatch):
    monkeypatch.setattr(api, "save_lang_pref", lambda lang: None)
    assert "выгрузка" in app.title()
    app.gran_box.set(i18n.tr("gran_AG4", "ru"))
    app.lang_var.set("en")
    app._on_lang_change()
    assert app.title() == "ComtradeLoader - Excel export"
    assert app.gran_box.get() == i18n.tr("gran_AG4", "en")
    assert app.run_btn.cget("text") == "Estimate"
    assert app.part_list.clear_btn.cget("text") == "Clear"
    assert app.fields_panel.field_checks[0][1].cget("text") == "Period (period)"
    app.lang_var.set("ru")
    app._on_lang_change()
    assert app.gran_box.get() == i18n.tr("gran_AG4", "ru")


def test_old_key_check_does_not_validate_new_key(app):
    app.token_var.set("a" * 32)
    app._token_checked("a" * 32, "")
    assert app.token_note.get()
    app.token_var.set("b" * 32)
    app._token_checked("a" * 32, "")
    assert app.token_note.get() == ""


def test_partner_search_keeps_hidden_selections(app):
    partners = app.part_list
    partners.set_items([("0", "World (0)"), ("643", "Russia (RUS)"), ("156", "China (CHN)")])
    assert partners.listbox.size() == 3
    partners.set_enabled(True)
    partners.listbox.selection_set(2)
    partners._on_select(None)
    partners.search_var.set("rus")
    assert partners.listbox.size() == 1
    partners.listbox.selection_set(0)
    partners._on_select(None)
    assert partners.selected == {"156", "643"}


def test_custom_codes_disable_hs_level(app):
    app.custom_codes_var.set("010121")
    assert str(app.gran_box.cget("state")) == "disabled"
    app.custom_codes_var.set("")
    assert str(app.gran_box.cget("state")) == "readonly"


def test_partial_workbook_after_failed_request(query, tmp_path, monkeypatch):
    query = replace(query, date_to=202402, fields=("period", "cmdCode", "primaryValue"))
    datasets = [planner.DatasetInfo("276", month, "H6", 10) for month in (202401, 202402)]
    plan = planner.build_plan(datasets, query, {})
    path = tmp_path / "partial.xlsx"
    responses = [[["202402", "010121", 100.0]], TimeoutError()]
    monkeypatch.setattr(api, "fetch_job_rows", Mock(side_effect=responses))
    monkeypatch.setattr(api, "MIN_INTERVAL", 0)
    events = SimpleQueue()
    download(query, plan, "", {}, path, "en", Event(), events)
    messages = []
    while not events.empty():
        messages.append(events.get())
    assert messages[-1] == ("done", 1, path, i18n.tr("err_timeout", "en"))
    with closing(openpyxl.load_workbook(path, read_only=True)) as book:
        assert list(book["Data"].values)[1:] == [("202402", "010121", 100)]
