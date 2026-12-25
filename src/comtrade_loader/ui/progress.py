import os
import queue
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, ttk

from comtrade_loader.domain import planner
from comtrade_loader.domain.i18n import get_lang, tr
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.infra.excel_writer import ExcelStreamWriter, build_output_path


def _fmt_int(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def ask_plan_confirmation(
    parent: tk.Tk, plan: planner.PlanEstimate, output_path: Path, lang: str | None = None
) -> Path | None:
    lng = lang or get_lang()
    chosen = None
    path_var = tk.StringVar(value=str(output_path))
    win = tk.Toplevel(parent)
    win.title(tr("confirm_title", lng))
    win.resizable(False, False)
    win.transient(parent)
    win.grab_set()

    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)

    rows = [
        ("confirm_datasets", _fmt_int(plan.datasets)),
        ("confirm_rows", tr("confirm_rows_val", lng, est=_fmt_int(plan.est_rows), cat=_fmt_int(plan.catalog_rows))),
        ("confirm_requests", f"~{_fmt_int(plan.est_requests)}"),
        ("confirm_limit", tr("confirm_limit_val", lng, calls=planner.DAILY_TOKEN_CALLS,
                             recs=_fmt_int(planner.MAX_RECORDS))),
        ("confirm_sheets", str(plan.excel_sheets)),
    ]
    for r, (key, value) in enumerate(rows):
        ttk.Label(body, text=tr(key, lng)).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 12))
        ttk.Label(body, text=value, font=("Segoe UI", 9, "bold")).grid(row=r, column=1, sticky="w", pady=3)

    def pick_path():
        cur_path = Path(path_var.get())
        selected = filedialog.asksaveasfilename(
            parent=win, title=tr("confirm_save_title", lng), initialdir=str(cur_path.parent),
            initialfile=cur_path.name, defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
        )
        if selected:
            path_var.set(selected)

    ttk.Label(body, text=tr("confirm_file", lng)).grid(row=len(rows), column=0, sticky="w", pady=3, padx=(0, 12))
    path_row = ttk.Frame(body)
    path_row.grid(row=len(rows), column=1, sticky="ew", pady=3)
    ttk.Label(path_row, textvariable=path_var, wraplength=380).pack(side="left", padx=(0, 8))
    ttk.Button(path_row, text=tr("btn_change", lng), command=pick_path).pack(side="right")

    if plan.exceeds_daily_limit:
        warn = tr("confirm_quota_warn", lng, req=plan.est_requests, limit=planner.DAILY_TOKEN_CALLS)
        ttk.Label(body, text=warn, foreground="#b45309", wraplength=540).grid(
            row=len(rows) + 1, column=0, columnspan=2, sticky="w", pady=(10, 4)
        )

    btns = ttk.Frame(win)
    btns.pack(anchor="e", padx=16, pady=(0, 16))

    def confirm():
        nonlocal chosen
        chosen = Path(path_var.get())
        win.destroy()

    ttk.Button(btns, text=tr("btn_cancel", lng), command=win.destroy).pack(side="right", padx=(8, 0))
    ttk.Button(btns, text=tr("btn_start", lng), command=confirm).pack(side="right")
    win.wait_window()
    return chosen


def download(cfg, plan, token, refs, path, lang, stop, events):
    pending = deque(plan.jobs)
    calls = 0
    elapsed = last_start = 0.0
    saved = writer = None
    note = ""
    try:
        writer = ExcelStreamWriter(path, cfg.fields, lang=lang)
        while pending and not stop.is_set():
            delay = api.MIN_INTERVAL - (time.monotonic() - last_start)
            if delay > 0 and stop.wait(delay):
                break
            job = pending.popleft()
            events.put(("status", tr("prog_fetching", lang, reporter=job.reporter, period=job.period)))
            last_start = time.monotonic()
            try:
                rows = api.fetch_job_rows(job, token, cfg.fields, cfg.freq)
            except api.TooManyRecordsError:
                parts = planner.split_job(job, refs)
                if not parts:
                    note = tr("prog_nosplit", lang)
                    break
                pending.extendleft(reversed(parts))
            except Exception as exc:
                note = api.format_user_error(exc, lang)
                break
            else:
                writer.write_rows(rows)
            calls += 1
            elapsed += time.monotonic() - last_start
            events.put(("progress", writer.total_rows, calls, len(pending), elapsed / calls))

        if not note and stop.is_set():
            note = tr("prog_stopped", lang)
        if writer.total_rows:
            events.put(("status", tr("prog_saving", lang)))
            saved = writer.save()
    except Exception as exc:
        note = api.format_user_error(exc, lang)
    finally:
        if writer is not None and saved is None:
            writer.close()
        events.put(("done", writer.total_rows if writer else 0, saved, note))


class ProgressDialog(tk.Toplevel):
    def __init__(self, parent, cfg, plan, token, split_refs, output_path):
        super().__init__(parent)
        self.lang = get_lang()
        self.title(tr("prog_title", self.lang))
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.estimate = plan.est_rows
        self.output_path = output_path
        self.stop_event = threading.Event()
        self.events = queue.SimpleQueue()

        self.progress_var = tk.DoubleVar()
        self.rows_var = tk.StringVar(value=tr("prog_rows_val", self.lang, cur="0", est=_fmt_int(plan.est_rows)))
        self.rem_var = tk.StringVar(value=_fmt_int(plan.est_requests))
        self.sec_var = tk.StringVar(value="-")
        self.eta_var = tk.StringVar(value="-")
        self.status_var = tk.StringVar(value=tr("prog_preparing", self.lang))

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._request_stop)
        args = cfg, plan, token, split_refs, output_path, self.lang, self.stop_event, self.events
        threading.Thread(target=download, args=args, daemon=True).start()
        self.after(150, self._poll)

    def _build_ui(self):
        box = ttk.Frame(self, padding=16)
        box.pack(fill="both", expand=True)

        ttk.Progressbar(box, variable=self.progress_var, maximum=100.0, length=520).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12)
        )
        metrics = [
            (tr("prog_m_rows", self.lang), self.rows_var, 1, 0),
            (tr("prog_m_rem", self.lang), self.rem_var, 1, 1),
            (tr("prog_m_sec", self.lang), self.sec_var, 2, 0),
            (tr("prog_m_eta", self.lang), self.eta_var, 2, 1),
        ]
        for title, var, row, col in metrics:
            cell = ttk.LabelFrame(box, text=title, padding=(10, 6))
            cell.grid(row=row, column=col, sticky="ew", padx=4, pady=4)
            ttk.Label(cell, textvariable=var, font=("Segoe UI", 11, "bold")).pack(anchor="w")

        box.columnconfigure(0, weight=1)
        box.columnconfigure(1, weight=1)

        ttk.Label(box, textvariable=self.status_var, wraplength=520).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(10, 12)
        )

        btns = ttk.Frame(box)
        btns.grid(row=4, column=0, columnspan=2, sticky="e")
        self.open_btn = ttk.Button(btns, text=tr("btn_open_folder", self.lang), command=self._open_folder)
        self.open_btn.state(["disabled"])
        self.open_btn.pack(side="left", padx=(0, 8))
        self.action_btn = ttk.Button(btns, text=tr("btn_stop_save", self.lang), command=self._request_stop)
        self.action_btn.pack(side="right")

    def _request_stop(self):
        self.stop_event.set()
        self.action_btn.configure(state="disabled")
        self.status_var.set(tr("prog_stopping", self.lang))

    def _open_folder(self):
        os.startfile(self.output_path.parent)

    def _poll(self):
        while not self.events.empty():
            match self.events.get_nowait():
                case "status", message:
                    self.status_var.set(message)
                case "progress", rows, calls, remaining, average:
                    self.estimate = max(rows, self.estimate)
                    self.progress_var.set(100 * calls / (calls + remaining))
                    self.rows_var.set(tr("prog_rows_val", self.lang, cur=_fmt_int(rows), est=_fmt_int(self.estimate)))
                    self.rem_var.set(_fmt_int(remaining))
                    self.sec_var.set(tr("prog_sec_val", self.lang, sec=average))
                    self.eta_var.set(planner.format_duration(remaining * average, self.lang))
                case "done", rows, path, note:
                    self._finish(rows, path, note)
                    return
        self.after(150, self._poll)

    def _finish(self, total_rows: int, saved_path: Path | None, stop_note: str):
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        if not stop_note:
            self.progress_var.set(100.0)
            self.rem_var.set("0")
            self.eta_var.set(planner.format_duration(0, self.lang))
        if saved_path is not None:
            prefix = f"{stop_note}\n" if stop_note else ""
            self.status_var.set(tr("prog_saved", self.lang, prefix=prefix, rows=_fmt_int(total_rows), path=saved_path))
            self.open_btn.configure(state="normal")
        else:
            self.status_var.set(stop_note or tr("prog_empty", self.lang))
        self.action_btn.configure(text=tr("btn_close", self.lang), state="normal", command=self.destroy)


def run_collection_flow(parent, cfg, plan, token, split_refs):
    path = build_output_path(cfg.freq, cfg.date_from, cfg.date_to)
    if selected := ask_plan_confirmation(parent, plan, path):
        ProgressDialog(parent, cfg, plan, token, split_refs, selected)
