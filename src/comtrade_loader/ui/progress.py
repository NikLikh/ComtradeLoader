import os
import queue
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import ttk

from comtrade_loader.domain import planner
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.infra.excel_writer import ExcelStreamWriter, build_output_path


def _fmt_int(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def ask_plan_confirmation(parent: tk.Misc, plan: planner.PlanEstimate, output_path: Path) -> bool:
    accepted = False
    win = tk.Toplevel(parent)
    win.title("Подтверждение сбора")
    win.resizable(False, False)
    win.transient(parent)
    win.grab_set()

    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)

    rows = [
        ("Найдено датасетов (страна x период):", _fmt_int(plan.datasets)),
        ("Оценка строк к сбору:", f"~{_fmt_int(plan.est_rows)} (в каталоге: {_fmt_int(plan.catalog_rows)})"),
        ("Оценка API-запросов:", f"~{_fmt_int(plan.est_requests)}"),
        (
            "Лимит бесплатного токена:",
            f"{planner.DAILY_TOKEN_CALLS} запросов/сутки, до {_fmt_int(planner.MAX_RECORDS)} строк/запрос",
        ),
        ("Листов Excel (.xlsx):", str(plan.excel_sheets)),
        ("Файл результата:", str(output_path)),
    ]
    for r, (label, val) in enumerate(rows):
        ttk.Label(body, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 12))
        ttk.Label(body, text=val, font=("Segoe UI", 9, "bold")).grid(row=r, column=1, sticky="w", pady=3)

    if plan.exceeds_daily_limit:
        warn = (
            f"Запросов (~{plan.est_requests}) больше дневного лимита токена ({planner.DAILY_TOKEN_CALLS}). "
            "При исчерпании квоты сбор остановится и сохранит собранную часть."
        )
        ttk.Label(body, text=warn, foreground="#b45309", wraplength=540).grid(
            row=len(rows), column=0, columnspan=2, sticky="w", pady=(10, 4)
        )

    btns = ttk.Frame(body)
    btns.grid(row=len(rows) + 1, column=0, columnspan=2, sticky="e", pady=(14, 0))

    def confirm() -> None:
        nonlocal accepted
        accepted = True
        win.destroy()

    ttk.Button(btns, text="Отмена", command=win.destroy).pack(side="right", padx=(8, 0))
    ttk.Button(btns, text="Начать сбор", command=confirm).pack(side="right")
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.wait_window()
    return accepted


class ProgressDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Misc,
        cfg: planner.QueryConfig,
        plan: planner.PlanEstimate,
        token: str,
        split_refs: dict[str, tuple[str, ...]],
        output_path: Path,
    ) -> None:
        super().__init__(parent)
        self.title("Сбор данных UN Comtrade")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.cfg = cfg
        self.plan = plan
        self.token = token
        self.split_refs = split_refs
        self.output_path = output_path
        self.stop_event = threading.Event()
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.finished = False

        self.progress_var = tk.DoubleVar(value=0.0)
        self.rows_var = tk.StringVar(value=f"0 из ~{_fmt_int(plan.est_rows)}")
        self.rem_var = tk.StringVar(value=_fmt_int(plan.est_requests))
        self.sec_var = tk.StringVar(value="-")
        self.eta_var = tk.StringVar(value="-")
        self.status_var = tk.StringVar(value="Подготовка к сбору...")

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._run_worker, daemon=True).start()
        self.after(150, self._poll)

    def _build_ui(self) -> None:
        box = ttk.Frame(self, padding=16)
        box.pack(fill="both", expand=True)

        ttk.Progressbar(box, variable=self.progress_var, maximum=100.0, length=520).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12)
        )
        metrics = [
            ("Собрано строк:", self.rows_var, 1, 0),
            ("Осталось запросов:", self.rem_var, 1, 1),
            ("Секунд на запрос:", self.sec_var, 2, 0),
            ("Оставшееся время:", self.eta_var, 2, 1),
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
        self.open_btn = ttk.Button(btns, text="Открыть папку Загрузки", command=self._open_folder, state="disabled")
        self.open_btn.pack(side="left", padx=(0, 8))
        self.action_btn = ttk.Button(btns, text="Остановить и сохранить", command=self._request_stop)
        self.action_btn.pack(side="right")

    def _request_stop(self) -> None:
        if self.finished:
            self.destroy()
            return
        self.stop_event.set()
        self.action_btn.configure(state="disabled")
        self.status_var.set("Остановка после текущего запроса и сохранение файла...")

    def _on_close(self) -> None:
        if self.finished:
            self.destroy()
        else:
            self._request_stop()

    def _open_folder(self) -> None:
        os.startfile(self.output_path.parent)

    def _run_worker(self) -> None:
        writer = ExcelStreamWriter(self.output_path, self.cfg.fields)
        pending = deque(self.plan.jobs)
        done_calls = 0
        total_req_time = 0.0
        est_rows = self.plan.est_rows
        last_start = 0.0
        stop_note = ""

        while pending and not self.stop_event.is_set():
            job = pending.popleft()
            self.events.put(("status", f"Загрузка: страна {job.reporter}, период {job.period}..."))
            wait_s = api.MIN_INTERVAL - (time.monotonic() - last_start)
            if wait_s > 0:
                time.sleep(wait_s)
            t0 = time.monotonic()
            last_start = t0
            try:
                rows = api.fetch_job_rows(job, self.token, self.cfg.fields, self.cfg.freq)
                writer.write_rows(rows)
            except api.TooManyRecordsError:
                children = planner.split_job(job, self.split_refs)
                if not children:
                    stop_note = "Один из срезов превышает 100 000 строк и не подлежит дальнейшему делению."
                    break
                for child in reversed(children):
                    pending.appendleft(child)
            except (api.ApiQuotaError, api.ApiAuthError, RuntimeError) as err:
                stop_note = str(err)
                break
            done_calls += 1
            total_req_time += time.monotonic() - t0
            est_rows = max(est_rows, writer.total_rows)
            self.events.put(("progress", (writer.total_rows, est_rows, done_calls, len(pending), total_req_time)))

        saved_path: Path | None = None
        if writer.total_rows > 0:
            self.events.put(("status", "Сохранение файла Excel..."))
            saved_path = writer.save()
        if not stop_note and self.stop_event.is_set():
            stop_note = "Остановлено пользователем."
        self.events.put(("done", (writer.total_rows, saved_path, stop_note)))

    def _poll(self) -> None:
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                self.status_var.set(str(payload))
            elif kind == "progress":
                fetched, est, done_calls, rem, total_t = payload  # type: ignore[misc]
                avg = total_t / max(1, done_calls)
                pct = min(100.0, 100.0 * done_calls / max(1, done_calls + rem))
                self.progress_var.set(pct)
                self.rows_var.set(f"{_fmt_int(fetched)} из ~{_fmt_int(est)}")
                self.rem_var.set(_fmt_int(rem))
                self.sec_var.set(f"{avg:.1f} с")
                self.eta_var.set(planner.format_duration(rem * avg))
            elif kind == "done":
                self._finish(*payload)  # type: ignore[misc]
                return
        self.after(150, self._poll)

    def _finish(self, total_rows: int, saved_path: Path | None, stop_note: str) -> None:
        self.finished = True
        if not stop_note:
            self.progress_var.set(100.0)
            self.rem_var.set("0")
            self.eta_var.set("0 с")
        if saved_path is not None:
            prefix = f"{stop_note} " if stop_note else "Готово. "
            self.status_var.set(f"{prefix}Сохранено {_fmt_int(total_rows)} строк: {saved_path}")
            self.open_btn.configure(state="normal")
        else:
            self.status_var.set(stop_note or "По выбранным параметрам данных нет (0 строк).")
        self.action_btn.configure(text="Закрыть", state="normal")


def run_collection_flow(
    parent: tk.Misc,
    cfg: planner.QueryConfig,
    plan: planner.PlanEstimate,
    token: str,
    split_refs: dict[str, tuple[str, ...]],
) -> None:
    out_path = build_output_path(cfg.freq, cfg.date_from, cfg.date_to)
    if ask_plan_confirmation(parent, plan, out_path):
        ProgressDialog(parent, cfg, plan, token, split_refs, out_path)
