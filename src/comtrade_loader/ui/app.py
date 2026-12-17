import contextlib
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from comtrade_loader.domain import planner
from comtrade_loader.domain.fields import FIELDS
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.ui.progress import run_collection_flow
from comtrade_loader.ui.widgets import FieldsPanel, SearchMultiList

PRIMARY_FLOWS: tuple[tuple[str, str], ...] = (
    ("M", "Импорт (M)"),
    ("X", "Экспорт (X)"),
    ("RX", "Реэкспорт (RX)"),
    ("RM", "Реимпорт (RM)"),
)
OTHER_FLOWS: tuple[str, ...] = ("DX", "FM", "MIP", "MOP", "XIP", "XOP")


class ComtradeApp(tk.Tk):
    def __init__(self, *, auto_load: bool = True) -> None:
        super().__init__()
        self.title("UN Comtrade - Выгрузка данных в Excel")
        self.geometry("920x700")
        self.minsize(840, 620)
        self.refs: api.ReferenceData | None = None
        self.busy = False

        self.token_var = tk.StringVar()
        self.show_token = False
        self.token_note = tk.StringVar()
        self.freq_var = tk.StringVar(value="M")
        self.gran_var = tk.StringVar(value=planner.GRANULARITIES[0][1])
        self.custom_codes_var = tk.StringVar()
        self.plus_var = tk.BooleanVar(value=True)
        self.all_reporters_var = tk.BooleanVar(value=False)
        self.partner_mode_var = tk.StringVar(value="all")
        self.status_var = tk.StringVar(value="Загрузка справочников UN Comtrade...")

        now = datetime.now()
        self.years = [str(y) for y in range(2000, now.year + 1)]
        self.months = [f"{m:02d}" for m in range(1, 13)]
        self.from_year = tk.StringVar(value=str(now.year))
        self.from_month = tk.StringVar(value="01")
        self.to_year = tk.StringVar(value=str(now.year))
        self.to_month = tk.StringVar(value=f"{now.month:02d}")

        self.flow_vars = {code: tk.BooleanVar(value=True) for code, _ in PRIMARY_FLOWS}
        self.other_flows_var = tk.BooleanVar(value=True)

        self._build_layout()
        self._toggle_freq()
        if auto_load:
            threading.Thread(target=self._load_refs_bg, daemon=True).start()

    def _build_layout(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.pack(fill="both", expand=True)

        self._build_token_row(root)
        self._build_params_row(root)
        self._build_lists_row(root)

        footer = ttk.Frame(root)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.status_var).pack(side="left")
        self.retry_btn = ttk.Button(footer, text="Повторить", command=self._reload_refs)
        self.run_btn = ttk.Button(footer, text="Рассчитать и собрать", command=self._start_plan, state="disabled")
        self.run_btn.pack(side="right")

    def _build_token_row(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="API-токен UN Comtrade", padding=8)
        frame.pack(fill="x", pady=(0, 8))

        self.token_entry = ttk.Entry(frame, textvariable=self.token_var, show="*", width=44)
        self.token_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(frame, text="Вставить", command=self._paste_token).pack(side="left", padx=2)
        self.eye_btn = ttk.Button(frame, text="Показать", command=self._toggle_token)
        self.eye_btn.pack(side="left", padx=2)
        ttk.Button(frame, text="Проверить", command=self._check_token).pack(side="left", padx=(2, 8))
        self.token_lbl = ttk.Label(frame, textvariable=self.token_note, width=22)
        self.token_lbl.pack(side="left")

    def _build_params_row(self, parent: ttk.Frame) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 8))

        left = ttk.LabelFrame(row, text="Гранулярность и период", padding=8)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        f_bar = ttk.Frame(left)
        f_bar.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        ttk.Label(f_bar, text="Частота:").pack(side="left", padx=(0, 8))
        for code, lbl in (("M", "Месяцы"), ("A", "Годы")):
            btn = ttk.Radiobutton(f_bar, text=lbl, variable=self.freq_var, value=code, command=self._toggle_freq)
            btn.pack(side="left", padx=(0, 8))

        ttk.Label(left, text="Период с:").grid(row=1, column=0, sticky="w", padx=(0, 4))
        fy = ttk.Combobox(left, textvariable=self.from_year, values=self.years, width=6, state="readonly")
        fy.grid(row=1, column=1, padx=2)
        self.from_m_box = ttk.Combobox(
            left, textvariable=self.from_month, values=self.months, width=4, state="readonly"
        )
        self.from_m_box.grid(row=1, column=2, padx=(2, 10))
        ttk.Label(left, text="по:").grid(row=1, column=3, sticky="w", padx=(0, 4))
        end_wrap = ttk.Frame(left)
        end_wrap.grid(row=1, column=4, sticky="w")
        ty = ttk.Combobox(end_wrap, textvariable=self.to_year, values=self.years, width=6, state="readonly")
        ty.pack(side="left", padx=2)
        self.to_m_box = ttk.Combobox(
            end_wrap, textvariable=self.to_month, values=self.months, width=4, state="readonly"
        )
        self.to_m_box.pack(side="left", padx=2)

        ttk.Label(left, text="Уровень товаров:").grid(row=2, column=0, sticky="w", pady=(8, 0), padx=(0, 4))
        self.gran_box = ttk.Combobox(
            left,
            textvariable=self.gran_var,
            values=[lbl for _, lbl in planner.GRANULARITIES],
            width=26,
            state="readonly",
        )
        self.gran_box.grid(row=2, column=1, columnspan=4, sticky="w", pady=(8, 0))

        ttk.Label(left, text="Коды HS (если нужны):").grid(row=3, column=0, sticky="w", pady=(6, 0), padx=(0, 4))
        ttk.Entry(left, textvariable=self.custom_codes_var, width=28).grid(
            row=3, column=1, columnspan=4, sticky="ew", pady=(6, 0)
        )
        self.custom_codes_var.trace_add("write", lambda *_: self._toggle_gran())
        ttk.Checkbutton(
            left, text="Полная детализация (2-й партнер, транспорт, таможня)", variable=self.plus_var
        ).grid(row=4, column=0, columnspan=5, sticky="w", pady=(8, 0))

        right = ttk.LabelFrame(row, text="Потоки торговли", padding=8)
        right.pack(side="left", fill="both")
        for code, label in PRIMARY_FLOWS:
            ttk.Checkbutton(right, text=label, variable=self.flow_vars[code]).pack(anchor="w", pady=1)
        ttk.Checkbutton(right, text="Прочие (DX, FM, переработка)", variable=self.other_flows_var).pack(
            anchor="w", pady=(4, 0)
        )

    def _build_lists_row(self, parent: ttk.Frame) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="both", expand=True)
        for col in range(3):
            row.columnconfigure(col, weight=1, uniform="lists")
        row.rowconfigure(0, weight=1)

        rep_box = ttk.LabelFrame(row, text="Страны-отчетчики", padding=6)
        rep_box.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        ttk.Checkbutton(
            rep_box, text="Все страны (большой объем)", variable=self.all_reporters_var, command=self._toggle_reporters
        ).pack(anchor="w", pady=(0, 4))
        self.rep_list = SearchMultiList(rep_box)
        self.rep_list.pack(fill="both", expand=True)

        part_box = ttk.LabelFrame(row, text="Страны-партнеры", padding=6)
        part_box.grid(row=0, column=1, sticky="nsew", padx=4)
        p_bar = ttk.Frame(part_box)
        p_bar.pack(fill="x", pady=(0, 4))
        for val, lbl in (("all", "Все"), ("world", "Мир (0)"), ("custom", "Выбрать")):
            ttk.Radiobutton(
                p_bar, text=lbl, variable=self.partner_mode_var, value=val, command=self._toggle_partners
            ).pack(side="left", padx=(0, 6))
        self.part_list = SearchMultiList(part_box)
        self.part_list.pack(fill="both", expand=True)
        self.part_list.set_enabled(False)

        fld_box = ttk.LabelFrame(row, text=f"Поля таблицы ({len(FIELDS)})", padding=6)
        fld_box.grid(row=0, column=2, sticky="nsew", padx=(4, 0))
        self.fields_panel = FieldsPanel(fld_box)
        self.fields_panel.pack(fill="both", expand=True)

    def _paste_token(self) -> None:
        with contextlib.suppress(tk.TclError):
            self.token_var.set(self.clipboard_get().strip())

    def _toggle_token(self) -> None:
        self.show_token = not self.show_token
        self.token_entry.configure(show="" if self.show_token else "*")
        self.eye_btn.configure(text="Скрыть" if self.show_token else "Показать")

    def _toggle_freq(self) -> None:
        state = "readonly" if self.freq_var.get() == "M" else "disabled"
        self.from_m_box.configure(state=state)
        self.to_m_box.configure(state=state)

    def _toggle_reporters(self) -> None:
        self.rep_list.set_enabled(not self.all_reporters_var.get())

    def _toggle_partners(self) -> None:
        self.part_list.set_enabled(self.partner_mode_var.get() == "custom")

    def _toggle_gran(self) -> None:
        self.gran_box.configure(state="disabled" if self.custom_codes_var.get().strip() else "readonly")

    def _ui(self, fn) -> None:
        with contextlib.suppress(tk.TclError, RuntimeError):
            self.after(0, fn)

    def _reload_refs(self) -> None:
        self.retry_btn.pack_forget()
        self.status_var.set("Загрузка справочников UN Comtrade...")
        threading.Thread(target=self._load_refs_bg, daemon=True).start()

    def _load_refs_bg(self) -> None:
        try:
            refs = api.load_references()
            self._ui(lambda: self._on_refs_ready(refs))
        except Exception as err:
            msg = api.format_user_error(err)
            self._ui(lambda: self._on_refs_error(msg))

    def _on_refs_ready(self, refs: api.ReferenceData) -> None:
        self.refs = refs
        self.retry_btn.pack_forget()
        self.rep_list.set_items(refs.reporters)
        self.part_list.set_items(refs.partners)
        self.run_btn.configure(state="normal")
        self.status_var.set("Справочники готовы.")

    def _on_refs_error(self, msg: str) -> None:
        self.status_var.set(msg)
        self.retry_btn.pack(side="left", padx=(8, 0))

    def _set_token_state(self, color: str, text: str) -> None:
        self.token_lbl.configure(foreground=color)
        self.token_note.set(text)

    def _check_token(self) -> None:
        tok = self.token_var.get().strip()
        if err := planner.validate_token(tok):
            self._set_token_state("#b91c1c", err)
            return
        self._set_token_state("#374151", "Проверка...")

        def worker() -> None:
            try:
                api.verify_token(tok)
                self._ui(lambda: self._set_token_state("#15803d", "Токен работает"))
            except Exception as err:
                msg = api.format_user_error(err)
                self._ui(lambda: self._set_token_state("#b91c1c", msg[:45]))

        threading.Thread(target=worker, daemon=True).start()

    def _collect_config(self) -> planner.QueryConfig | None:
        freq = self.freq_var.get()
        if freq == "A":
            date_from, date_to = int(self.from_year.get()), int(self.to_year.get())
        else:
            date_from = int(self.from_year.get()) * 100 + int(self.from_month.get())
            date_to = int(self.to_year.get()) * 100 + int(self.to_month.get())

        hs_level = {lbl: code for code, lbl in planner.GRANULARITIES}[self.gran_var.get()]
        raw_codes = [c.strip().upper() for c in self.custom_codes_var.get().replace(";", ",").split(",") if c.strip()]

        if not self.all_reporters_var.get() and not self.rep_list.selected:
            messagebox.showwarning("Страна не выбрана", "Выберите страну-отчетчика или отметьте \"Все страны\".")
            return None
        reporters = () if self.all_reporters_var.get() else tuple(sorted(self.rep_list.selected))

        p_mode = self.partner_mode_var.get()
        if p_mode == "all":
            partners: tuple[str, ...] = ()
        elif p_mode == "world":
            partners = ("0",)
        else:
            if not self.part_list.selected:
                messagebox.showwarning("Партнер не выбран", "Выберите партнеров или режим \"Все\" / \"Мир\".")
                return None
            partners = tuple(sorted(self.part_list.selected))

        flows_list = [code for code, var in self.flow_vars.items() if var.get()]
        if self.other_flows_var.get():
            flows_list.extend(OTHER_FLOWS)
        if not flows_list:
            messagebox.showwarning("Поток не выбран", "Выберите хотя бы один поток торговли.")
            return None
        all_selected = len(flows_list) == len(PRIMARY_FLOWS) + len(OTHER_FLOWS)
        flows = () if all_selected else tuple(flows_list)

        return planner.QueryConfig(
            freq=freq,
            date_from=date_from,
            date_to=date_to,
            hs_level=hs_level,
            custom_codes=tuple(raw_codes),
            breakdown="plus" if self.plus_var.get() else "classic",
            reporters=reporters,
            partners=partners,
            flows=flows,
            mots=(),
            customs=(),
            fields=self.fields_panel.selected_names(),
        )

    def _start_plan(self) -> None:
        if self.busy or self.refs is None:
            return
        cfg = self._collect_config()
        if cfg is None:
            return
        token = self.token_var.get().strip()
        if err := planner.validate_config(cfg, token):
            messagebox.showwarning("Проверьте параметры", err)
            return

        self.busy = True
        self.run_btn.configure(state="disabled")
        self.status_var.set("Запрос каталога UN Comtrade для оценки объема...")
        periods = planner.expand_periods(cfg.freq, cfg.date_from, cfg.date_to)
        refs = self.refs

        def worker() -> None:
            try:
                datasets = api.fetch_availability(cfg.freq, periods, cfg.reporters)
                plan = planner.build_plan(datasets, cfg, refs.as_split_refs())
                self._ui(lambda: self._on_plan_ready(cfg, plan, token, refs.as_split_refs()))
            except Exception as exc:
                msg = api.format_user_error(exc)
                self._ui(lambda: self._on_plan_error(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ready(
        self, cfg: planner.QueryConfig, plan: planner.PlanEstimate, token: str, split_refs: dict[str, tuple[str, ...]]
    ) -> None:
        self.busy = False
        self.run_btn.configure(state="normal")
        self.status_var.set("Расчет завершен.")
        if plan.datasets == 0:
            messagebox.showinfo("Данных нет", "В UN Comtrade нет опубликованных данных за выбранный период и страны.")
            return
        run_collection_flow(self, cfg, plan, token, split_refs)

    def _on_plan_error(self, message: str) -> None:
        self.busy = False
        self.run_btn.configure(state="normal")
        self.status_var.set("Ошибка расчета.")
        messagebox.showerror("Ошибка", message)
