import contextlib
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from comtrade_loader.domain import planner
from comtrade_loader.domain.fields import FIELDS
from comtrade_loader.domain.i18n import SUPPORTED_LANGS, set_lang, tr
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.ui.progress import run_collection_flow
from comtrade_loader.ui.widgets import FieldsPanel, SearchMultiList

PRIMARY_FLOW_CODES = ("M", "X", "RX", "RM")
OTHER_FLOWS = ("DX", "FM", "MIP", "MOP", "XIP", "XOP")


class ComtradeApp(tk.Tk):
    def __init__(self, *, auto_load: bool = True, lang: str | None = None):
        super().__init__()
        init_lang = set_lang(lang or api.load_lang_pref())
        self.lang_var = tk.StringVar(value=init_lang)
        self._tr_widgets = []
        self._status_key = ""
        self._token_note_key = ""

        self.title(tr("app_title", init_lang))
        scale = self.winfo_fpixels("1i") / 96
        width = min(round(960 * scale), self.winfo_screenwidth() - 40)
        height = min(round(680 * scale), self.winfo_screenheight() - round(90 * scale))
        self.geometry(f"{width}x{height}")
        self.minsize(min(840, width), min(620, height))
        self.refs: api.ReferenceData | None = None

        self.token_var = tk.StringVar()
        self.token_note = tk.StringVar()
        self.custom_codes_var = tk.StringVar()
        self.show_token = False
        self.freq_var, self.partner_mode_var = tk.StringVar(value="M"), tk.StringVar(value="all")
        self.plus_var, self.all_reporters_var = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.status_var = tk.StringVar()

        now = datetime.now()
        self.years = [str(y) for y in range(2000, now.year + 1)]
        self.months = [f"{m:02d}" for m in range(1, 13)]
        self.from_year, self.from_month = tk.StringVar(value=str(now.year)), tk.StringVar(value="01")
        self.to_year, self.to_month = tk.StringVar(value=str(now.year)), tk.StringVar(value=f"{now.month:02d}")
        self.flow_vars = {code: tk.BooleanVar(value=True) for code in PRIMARY_FLOW_CODES}
        self.other_flows_var = tk.BooleanVar(value=True)

        self._build_layout()
        if auto_load:
            self._reload_refs()

    def _mk(self, cls, parent, key, **kw):
        widget = cls(parent, text=tr(key), **kw)
        self._tr_widgets.append((widget, key))
        return widget

    def _set_status(self, key=""):
        self._status_key = key
        self.status_var.set(tr(key) if key else "")

    def _build_layout(self):
        root = ttk.Frame(self, padding=12)
        root.pack(fill="both", expand=True)
        self._build_token_row(root)
        self._build_params_row(root)
        self._build_lists_row(root)

        footer = ttk.Frame(root)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.status_var).pack(side="left")
        self.retry_btn = self._mk(ttk.Button, footer, "btn_retry", command=self._reload_refs)
        self.run_btn = self._mk(ttk.Button, footer, "btn_run", command=self._start_plan, state="disabled")
        self.run_btn.pack(side="right")
        lang_bar = ttk.Frame(footer)
        lang_bar.pack(side="right", padx=(0, 12))
        for code in SUPPORTED_LANGS:
            button = ttk.Radiobutton(lang_bar, text=code.upper(), variable=self.lang_var, value=code)
            button.configure(command=self._on_lang_change)
            button.pack(side="left", padx=2)

    def _build_token_row(self, parent: ttk.Frame):
        frame = self._mk(ttk.LabelFrame, parent, "frame_token", padding=8)
        frame.pack(fill="x", pady=(0, 8))
        self.token_entry = ttk.Entry(frame, textvariable=self.token_var, show="*", width=20)
        self.token_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._mk(ttk.Button, frame, "btn_paste", command=self._paste_token).pack(side="left", padx=2)
        self.eye_btn = ttk.Button(frame, text=tr("btn_show"), command=self._toggle_token)
        self.eye_btn.pack(side="left", padx=2)
        self.verify_btn = self._mk(ttk.Button, frame, "btn_verify", command=self._check_token)
        self.verify_btn.pack(side="left", padx=(2, 8))
        ttk.Label(frame, textvariable=self.token_note).pack(side="left")
        self.token_var.trace_add("write", lambda *_: self._set_token_state(""))

    def _build_params_row(self, parent: ttk.Frame):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 8))
        left = self._mk(ttk.LabelFrame, row, "frame_params", padding=8)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        f_bar = ttk.Frame(left)
        f_bar.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))
        for code, key in (("M", "freq_m"), ("A", "freq_a")):
            self._mk(ttk.Radiobutton, f_bar, key, variable=self.freq_var, value=code, command=self._toggle_freq).pack(
                side="left", padx=(0, 8)
            )

        def period(col, key, year, month):
            self._mk(ttk.Label, left, key).grid(row=1, column=col, sticky="w", padx=(0, 4))
            dates = ttk.Frame(left)
            dates.grid(row=1, column=col + 1, sticky="w", padx=(0, 8))
            years = ttk.Combobox(dates, textvariable=year, values=self.years, width=6, state="readonly")
            years.pack(side="left", padx=2)
            months = ttk.Combobox(dates, textvariable=month, values=self.months, width=4, state="readonly")
            months.pack(side="left", padx=2)
            return months

        self.from_m_box = period(0, "lbl_from", self.from_year, self.from_month)
        self.to_m_box = period(2, "lbl_to", self.to_year, self.to_month)

        self._mk(ttk.Label, left, "lbl_gran").grid(row=2, column=0, sticky="w", pady=(8, 0), padx=(0, 4))
        self.gran_box = ttk.Combobox(left, values=planner.granularity_labels(), width=26, state="readonly")
        self.gran_box.current(0)
        self.gran_box.grid(row=2, column=1, columnspan=3, sticky="w", pady=(8, 0))

        self._mk(ttk.Label, left, "lbl_hs").grid(row=3, column=0, sticky="w", pady=(6, 0), padx=(0, 4))
        hs_entry = ttk.Entry(left, textvariable=self.custom_codes_var, width=28)
        hs_entry.grid(row=3, column=1, columnspan=3, sticky="ew", pady=(6, 0))
        self.custom_codes_var.trace_add("write", lambda *_: self._toggle_gran())
        self._mk(ttk.Checkbutton, left, "chk_plus", variable=self.plus_var).grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(8, 0)
        )

        right = self._mk(ttk.LabelFrame, row, "frame_flows", padding=8)
        right.pack(side="left", fill="both")
        for code in PRIMARY_FLOW_CODES:
            self._mk(ttk.Checkbutton, right, f"flow_{code}", variable=self.flow_vars[code]).pack(anchor="w", pady=1)
        self._mk(ttk.Checkbutton, right, "flow_other", variable=self.other_flows_var).pack(anchor="w", pady=(4, 0))

    def _build_lists_row(self, parent: ttk.Frame):
        row = ttk.Frame(parent)
        row.pack(fill="both", expand=True)
        for col in range(3):
            row.columnconfigure(col, weight=1, uniform="lists")
        row.rowconfigure(0, weight=1)

        rep_box = self._mk(ttk.LabelFrame, row, "frame_reporters", padding=6)
        rep_box.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        self._mk(
            ttk.Checkbutton, rep_box, "chk_all_reporters", variable=self.all_reporters_var,
            command=lambda: self.rep_list.set_enabled(not self.all_reporters_var.get()),
        ).pack(anchor="w", pady=(0, 4))
        self.rep_list = SearchMultiList(rep_box)
        self.rep_list.pack(fill="both", expand=True)

        part_box = self._mk(ttk.LabelFrame, row, "frame_partners", padding=6)
        part_box.grid(row=0, column=1, sticky="nsew", padx=4)
        p_bar = ttk.Frame(part_box)
        p_bar.pack(fill="x", pady=(0, 4))
        for val, key in (("all", "part_all"), ("world", "part_world"), ("custom", "part_custom")):
            self._mk(
                ttk.Radiobutton, p_bar, key, variable=self.partner_mode_var, value=val, command=self._toggle_partners
            ).pack(side="left", padx=(0, 6))
        self.part_list = SearchMultiList(part_box)
        self.part_list.pack(fill="both", expand=True)
        self.part_list.set_enabled(False)

        self.fld_box = ttk.LabelFrame(row, text=tr("frame_fields", n=len(FIELDS)), padding=6)
        self.fld_box.grid(row=0, column=2, sticky="nsew", padx=(4, 0))
        self.fields_panel = FieldsPanel(self.fld_box)
        self.fields_panel.pack(fill="both", expand=True)

    def _on_lang_change(self):
        lang = set_lang(self.lang_var.get())
        api.save_lang_pref(lang)
        level = self.gran_box.current()
        self.gran_box.configure(values=planner.granularity_labels())
        self.gran_box.current(level)

        self.title(tr("app_title", lang))
        for widget, key in self._tr_widgets:
            widget.configure(text=tr(key, lang))
        self.fld_box.configure(text=tr("frame_fields", lang, n=len(FIELDS)))
        self.eye_btn.configure(text=tr("btn_hide" if self.show_token else "btn_show", lang))
        self.rep_list.apply_lang(lang)
        self.part_list.apply_lang(lang)
        self.fields_panel.apply_lang(lang)
        self._set_status(self._status_key)
        self._set_token_state(self._token_note_key)

    def _paste_token(self):
        with contextlib.suppress(tk.TclError):
            self.token_var.set(self.clipboard_get().strip())

    def _toggle_token(self):
        self.show_token = not self.show_token
        self.token_entry.configure(show="" if self.show_token else "*")
        self.eye_btn.configure(text=tr("btn_hide" if self.show_token else "btn_show"))

    def _toggle_freq(self):
        state = "readonly" if self.freq_var.get() == "M" else "disabled"
        self.from_m_box.configure(state=state)
        self.to_m_box.configure(state=state)

    def _toggle_partners(self):
        self.part_list.set_enabled(self.partner_mode_var.get() == "custom")

    def _toggle_gran(self):
        self.gran_box.configure(state="disabled" if self.custom_codes_var.get().strip() else "readonly")

    def _ui(self, fn, *args):
        with contextlib.suppress(tk.TclError, RuntimeError):
            self.after(0, fn, *args)

    def _reload_refs(self):
        self.retry_btn.pack_forget()
        self._set_status("status_loading_refs")
        threading.Thread(target=self._load_refs_bg, daemon=True).start()

    def _load_refs_bg(self):
        try:
            refs = api.load_references()
            self._ui(self._on_refs_ready, refs)
        except Exception as err:
            self._ui(self._on_refs_error, api.format_user_error(err))

    def _on_refs_ready(self, refs: api.ReferenceData):
        self.refs = refs
        self.rep_list.set_items(refs.reporters)
        self.part_list.set_items(refs.partners)
        self.run_btn.configure(state="normal")
        self._set_status()

    def _on_refs_error(self, msg: str):
        self._set_status()
        self.retry_btn.pack(side="left", padx=(8, 0))
        messagebox.showerror(tr("err_title"), msg)

    def _set_token_state(self, key):
        self._token_note_key = key
        self.token_note.set(tr(key) if key else "")

    def _check_token(self):
        token = self.token_var.get().strip()
        if err := planner.validate_token(token):
            messagebox.showwarning(tr("frame_token"), err)
            return
        self.verify_btn.configure(state="disabled")
        self._set_token_state("token_checking")

        def worker():
            try:
                api.verify_token(token)
            except Exception as exc:
                self._ui(self._token_checked, token, api.format_user_error(exc))
            else:
                self._ui(self._token_checked, token, "")

        threading.Thread(target=worker, daemon=True).start()

    def _token_checked(self, token, error):
        self.verify_btn.configure(state="normal")
        if token != self.token_var.get().strip():
            return
        self._set_token_state("" if error else "token_ok")
        if error:
            messagebox.showerror(tr("frame_token"), error)

    def _collect_config(self) -> planner.QueryConfig | None:
        freq = self.freq_var.get()
        date_from, date_to = int(self.from_year.get()), int(self.to_year.get())
        if freq == "M":
            date_from = date_from * 100 + int(self.from_month.get())
            date_to = date_to * 100 + int(self.to_month.get())

        hs_level = planner.GRANULARITY_CODES[self.gran_box.current()]
        codes = self.custom_codes_var.get().upper().replace(";", ",").split(",")
        if not self.all_reporters_var.get() and not self.rep_list.selected:
            messagebox.showwarning(tr("warn_params_title"), tr("warn_no_reporter"))
            return None
        reporters = () if self.all_reporters_var.get() else tuple(sorted(self.rep_list.selected))

        mode = self.partner_mode_var.get()
        partners = ("0",) if mode == "world" else ()
        if mode == "custom":
            partners = tuple(sorted(self.part_list.selected))
            if not partners:
                messagebox.showwarning(tr("warn_params_title"), tr("warn_no_partner"))
                return None

        flows_list = [code for code, var in self.flow_vars.items() if var.get()]
        if self.other_flows_var.get():
            flows_list.extend(OTHER_FLOWS)
        if not flows_list:
            messagebox.showwarning(tr("warn_params_title"), tr("warn_no_flow"))
            return None
        all_selected = len(flows_list) == len(PRIMARY_FLOW_CODES) + len(OTHER_FLOWS)
        return planner.QueryConfig(
            freq=freq, date_from=date_from, date_to=date_to, hs_level=hs_level,
            custom_codes=tuple(code.strip() for code in codes if code.strip()),
            breakdown="plus" if self.plus_var.get() else "classic", reporters=reporters, partners=partners,
            flows=() if all_selected else tuple(flows_list), mots=(), customs=(),
            fields=self.fields_panel.selected_names(),
        )

    def _start_plan(self):
        if self.refs is None or (cfg := self._collect_config()) is None:
            return
        token = self.token_var.get().strip()
        if err := planner.validate_config(cfg, token, self.lang_var.get()):
            messagebox.showwarning(tr("warn_params_title"), err)
            return
        self.run_btn.configure(state="disabled")
        self._set_status("status_planning")
        periods = planner.expand_periods(cfg.freq, cfg.date_from, cfg.date_to)
        refs = self.refs.as_split_refs()

        def worker():
            try:
                datasets = api.fetch_availability(cfg.freq, periods, cfg.reporters)
                plan = planner.build_plan(datasets, cfg, refs)
                self._ui(self._on_plan_ready, cfg, plan, token, refs)
            except Exception as exc:
                self._ui(self._on_plan_error, api.format_user_error(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ready(self, cfg, plan, token, split_refs):
        self.run_btn.configure(state="normal")
        self._set_status()
        if plan.datasets == 0:
            messagebox.showinfo(tr("info_no_data_title"), tr("info_no_data"))
            return
        run_collection_flow(self, cfg, plan, token, split_refs)

    def _on_plan_error(self, message: str):
        self.run_btn.configure(state="normal")
        self._set_status()
        messagebox.showerror(tr("err_title"), message)
