import contextlib
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import Any

from comtrade_loader.domain import planner
from comtrade_loader.domain.fields import FIELDS
from comtrade_loader.domain.i18n import SUPPORTED_LANGS, set_lang, tr
from comtrade_loader.infra import comtrade_api as api
from comtrade_loader.ui.progress import run_collection_flow
from comtrade_loader.ui.widgets import FieldsPanel, SearchMultiList

PRIMARY_FLOW_CODES: tuple[str, ...] = ("M", "X", "RX", "RM")
OTHER_FLOWS: tuple[str, ...] = ("DX", "FM", "MIP", "MOP", "XIP", "XOP")


class ComtradeApp(tk.Tk):
    def __init__(self, *, auto_load: bool = True, lang: str | None = None) -> None:
        super().__init__()
        init_lang = set_lang(lang if lang in SUPPORTED_LANGS else api.load_lang_pref())
        self.lang_var = tk.StringVar(value=init_lang)
        self._tr_widgets: list[tuple[Any, str]] = []
        self._status_key: str | None = "status_loading_refs"
        self._token_note_key: str | None = None

        self.title(tr("app_title", init_lang))
        self.geometry("920x700")
        self.minsize(840, 620)
        self.refs: api.ReferenceData | None = None
        self.busy = False

        self.token_var, self.token_note, self.custom_codes_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.show_token = False
        self.freq_var, self.partner_mode_var = tk.StringVar(value="M"), tk.StringVar(value="all")
        self._gran_items = planner.granularity_items(init_lang)
        self.gran_var = tk.StringVar(value=self._gran_items[0][1])
        self.plus_var, self.all_reporters_var = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value=tr("status_loading_refs", init_lang))

        now = datetime.now()
        self.years = [str(y) for y in range(2000, now.year + 1)]
        self.months = [f"{m:02d}" for m in range(1, 13)]
        self.from_year, self.from_month = tk.StringVar(value=str(now.year)), tk.StringVar(value="01")
        self.to_year, self.to_month = tk.StringVar(value=str(now.year)), tk.StringVar(value=f"{now.month:02d}")
        self.flow_vars = {code: tk.BooleanVar(value=True) for code in PRIMARY_FLOW_CODES}
        self.other_flows_var = tk.BooleanVar(value=True)

        self._build_layout()
        self._toggle_freq()
        if auto_load:
            threading.Thread(target=self._load_refs_bg, daemon=True).start()

    def _mk(self, cls: Any, parent: Any, key: str, **kw: Any) -> Any:
        widget = cls(parent, text=self._t(key), **kw)
        self._tr_widgets.append((widget, key))
        return widget

    def _t(self, key: str, **kwargs: object) -> str:
        return tr(key, self.lang_var.get(), **kwargs)

    def _set_status(self, key: str | None = None, text: str | None = None) -> None:
        self._status_key = key
        self.status_var.set(self._t(key) if key else (text or ""))

    def _build_layout(self) -> None:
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
        for code, lbl in (("ru", "RU"), ("en", "EN")):
            ttk.Radiobutton(
                lang_bar, text=lbl, variable=self.lang_var, value=code, command=self._on_lang_change
            ).pack(side="left", padx=2)

    def _build_token_row(self, parent: ttk.Frame) -> None:
        frame = self._mk(ttk.LabelFrame, parent, "frame_token", padding=8)
        frame.pack(fill="x", pady=(0, 8))
        self.token_entry = ttk.Entry(frame, textvariable=self.token_var, show="*", width=44)
        self.token_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._mk(ttk.Button, frame, "btn_paste", command=self._paste_token).pack(side="left", padx=2)
        self.eye_btn = ttk.Button(frame, text=self._t("btn_show"), command=self._toggle_token)
        self.eye_btn.pack(side="left", padx=2)
        self._mk(ttk.Button, frame, "btn_verify", command=self._check_token).pack(side="left", padx=(2, 8))
        self.token_lbl = ttk.Label(frame, textvariable=self.token_note, width=22)
        self.token_lbl.pack(side="left")

    def _build_params_row(self, parent: ttk.Frame) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 8))
        left = self._mk(ttk.LabelFrame, row, "frame_params", padding=8)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        f_bar = ttk.Frame(left)
        f_bar.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        self._mk(ttk.Label, f_bar, "lbl_freq").pack(side="left", padx=(0, 8))
        for code, key in (("M", "freq_m"), ("A", "freq_a")):
            self._mk(ttk.Radiobutton, f_bar, key, variable=self.freq_var, value=code, command=self._toggle_freq).pack(
                side="left", padx=(0, 8)
            )

        self._mk(ttk.Label, left, "lbl_from").grid(row=1, column=0, sticky="w", padx=(0, 4))
        ro = {"state": "readonly"}
        ttk.Combobox(left, textvariable=self.from_year, values=self.years, width=6, **ro).grid(row=1, column=1, padx=2)
        self.from_m_box = ttk.Combobox(left, textvariable=self.from_month, values=self.months, width=4, **ro)
        self.from_m_box.grid(row=1, column=2, padx=(2, 10))
        self._mk(ttk.Label, left, "lbl_to").grid(row=1, column=3, sticky="w", padx=(0, 4))
        end_wrap = ttk.Frame(left)
        end_wrap.grid(row=1, column=4, sticky="w")
        ttk.Combobox(end_wrap, textvariable=self.to_year, values=self.years, width=6, **ro).pack(side="left", padx=2)
        self.to_m_box = ttk.Combobox(end_wrap, textvariable=self.to_month, values=self.months, width=4, **ro)
        self.to_m_box.pack(side="left", padx=2)

        self._mk(ttk.Label, left, "lbl_gran").grid(row=2, column=0, sticky="w", pady=(8, 0), padx=(0, 4))
        self.gran_box = ttk.Combobox(
            left, textvariable=self.gran_var, values=[lbl for _, lbl in self._gran_items], width=26, **ro
        )
        self.gran_box.grid(row=2, column=1, columnspan=4, sticky="w", pady=(8, 0))

        self._mk(ttk.Label, left, "lbl_hs").grid(row=3, column=0, sticky="w", pady=(6, 0), padx=(0, 4))
        hs_entry = ttk.Entry(left, textvariable=self.custom_codes_var, width=28)
        hs_entry.grid(row=3, column=1, columnspan=4, sticky="ew", pady=(6, 0))
        self.custom_codes_var.trace_add("write", lambda *_: self._toggle_gran())
        plus_chk = self._mk(ttk.Checkbutton, left, "chk_plus", variable=self.plus_var)
        plus_chk.grid(row=4, column=0, columnspan=5, sticky="w", pady=(8, 0))

        right = self._mk(ttk.LabelFrame, row, "frame_flows", padding=8)
        right.pack(side="left", fill="both")
        for code in PRIMARY_FLOW_CODES:
            self._mk(ttk.Checkbutton, right, f"flow_{code}", variable=self.flow_vars[code]).pack(anchor="w", pady=1)
        self._mk(ttk.Checkbutton, right, "flow_other", variable=self.other_flows_var).pack(anchor="w", pady=(4, 0))

    def _build_lists_row(self, parent: ttk.Frame) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="both", expand=True)
        for col in range(3):
            row.columnconfigure(col, weight=1, uniform="lists")
        row.rowconfigure(0, weight=1)

        lang = self.lang_var.get()
        rep_box = self._mk(ttk.LabelFrame, row, "frame_reporters", padding=6)
        rep_box.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        self._mk(
            ttk.Checkbutton, rep_box, "chk_all_reporters", variable=self.all_reporters_var,
            command=lambda: self.rep_list.set_enabled(not self.all_reporters_var.get()),
        ).pack(anchor="w", pady=(0, 4))
        self.rep_list = SearchMultiList(rep_box, lang=lang)
        self.rep_list.pack(fill="both", expand=True)

        part_box = self._mk(ttk.LabelFrame, row, "frame_partners", padding=6)
        part_box.grid(row=0, column=1, sticky="nsew", padx=4)
        p_bar = ttk.Frame(part_box)
        p_bar.pack(fill="x", pady=(0, 4))
        for val, key in (("all", "part_all"), ("world", "part_world"), ("custom", "part_custom")):
            rb = self._mk(
                ttk.Radiobutton, p_bar, key, variable=self.partner_mode_var, value=val, command=self._toggle_partners
            )
            rb.pack(side="left", padx=(0, 6))
        self.part_list = SearchMultiList(part_box, lang=lang)
        self.part_list.pack(fill="both", expand=True)
        self.part_list.set_enabled(False)

        self.fld_box = ttk.LabelFrame(row, text=self._t("frame_fields", n=len(FIELDS)), padding=6)
        self.fld_box.grid(row=0, column=2, sticky="nsew", padx=(4, 0))
        self.fields_panel = FieldsPanel(self.fld_box, lang=lang)
        self.fields_panel.pack(fill="both", expand=True)

    def _on_lang_change(self, *, save: bool = True) -> None:
        lang = set_lang(self.lang_var.get())
        if save:
            api.save_lang_pref(lang)
        cur_gran_code = {lbl: code for code, lbl in self._gran_items}.get(self.gran_var.get(), "AG6")
        self._gran_items = planner.granularity_items(lang)
        self.gran_box.configure(values=[lbl for _, lbl in self._gran_items])
        self.gran_var.set(dict(self._gran_items)[cur_gran_code])

        self.title(tr("app_title", lang))
        for widget, key in self._tr_widgets:
            widget.configure(text=tr(key, lang))
        self.fld_box.configure(text=tr("frame_fields", lang, n=len(FIELDS)))
        self.eye_btn.configure(text=tr("btn_hide" if self.show_token else "btn_show", lang))
        self.rep_list.apply_lang(lang)
        self.part_list.apply_lang(lang)
        self.fields_panel.apply_lang(lang)
        if self._status_key:
            self.status_var.set(tr(self._status_key, lang))
        if self._token_note_key:
            self.token_note.set(tr(self._token_note_key, lang))

    def _paste_token(self) -> None:
        with contextlib.suppress(tk.TclError):
            self.token_var.set(self.clipboard_get().strip())

    def _toggle_token(self) -> None:
        self.show_token = not self.show_token
        self.token_entry.configure(show="" if self.show_token else "*")
        self.eye_btn.configure(text=self._t("btn_hide" if self.show_token else "btn_show"))

    def _toggle_freq(self) -> None:
        state = "readonly" if self.freq_var.get() == "M" else "disabled"
        self.from_m_box.configure(state=state)
        self.to_m_box.configure(state=state)

    def _toggle_partners(self) -> None:
        self.part_list.set_enabled(self.partner_mode_var.get() == "custom")

    def _toggle_gran(self) -> None:
        self.gran_box.configure(state="disabled" if self.custom_codes_var.get().strip() else "readonly")

    def _ui(self, fn) -> None:
        with contextlib.suppress(tk.TclError, RuntimeError):
            self.after(0, fn)

    def _reload_refs(self) -> None:
        self.retry_btn.pack_forget()
        self._set_status("status_loading_refs")
        threading.Thread(target=self._load_refs_bg, daemon=True).start()

    def _load_refs_bg(self) -> None:
        try:
            refs = api.load_references()
            self._ui(lambda: self._on_refs_ready(refs))
        except Exception as err:
            msg = api.format_user_error(err, self.lang_var.get())
            self._ui(lambda: self._on_refs_error(msg))

    def _on_refs_ready(self, refs: api.ReferenceData) -> None:
        self.refs = refs
        self.retry_btn.pack_forget()
        self.rep_list.set_items(refs.reporters)
        self.part_list.set_items(refs.partners)
        self.run_btn.configure(state="normal")
        self._set_status("status_refs_ready")

    def _on_refs_error(self, msg: str) -> None:
        self._set_status(text=msg)
        self.retry_btn.pack(side="left", padx=(8, 0))

    def _set_token_state(self, color: str, text: str, key: str | None = None) -> None:
        self._token_note_key = key
        self.token_lbl.configure(foreground=color)
        self.token_note.set(text)

    def _check_token(self) -> None:
        tok, lang = self.token_var.get().strip(), self.lang_var.get()
        if err := planner.validate_token(tok, lang):
            self._set_token_state("#b91c1c", err)
            return
        self._set_token_state("#374151", tr("token_checking", lang), "token_checking")

        def worker() -> None:
            try:
                api.verify_token(tok)
                self._ui(lambda: self._set_token_state("#15803d", self._t("token_ok"), "token_ok"))
            except Exception as err:
                msg = api.format_user_error(err, self.lang_var.get())
                self._ui(lambda: self._set_token_state("#b91c1c", msg[:45]))

        threading.Thread(target=worker, daemon=True).start()

    def _collect_config(self) -> planner.QueryConfig | None:
        freq = self.freq_var.get()
        if freq == "A":
            date_from, date_to = int(self.from_year.get()), int(self.to_year.get())
        else:
            date_from = int(self.from_year.get()) * 100 + int(self.from_month.get())
            date_to = int(self.to_year.get()) * 100 + int(self.to_month.get())

        hs_level = {lbl: code for code, lbl in self._gran_items}[self.gran_var.get()]
        raw_codes = [c.strip().upper() for c in self.custom_codes_var.get().replace(";", ",").split(",") if c.strip()]
        if not self.all_reporters_var.get() and not self.rep_list.selected:
            messagebox.showwarning(self._t("warn_no_reporter_title"), self._t("warn_no_reporter"))
            return None
        reporters = () if self.all_reporters_var.get() else tuple(sorted(self.rep_list.selected))

        p_mode = self.partner_mode_var.get()
        if p_mode == "all":
            partners: tuple[str, ...] = ()
        elif p_mode == "world":
            partners = ("0",)
        else:
            if not self.part_list.selected:
                messagebox.showwarning(self._t("warn_no_partner_title"), self._t("warn_no_partner"))
                return None
            partners = tuple(sorted(self.part_list.selected))

        flows_list = [code for code, var in self.flow_vars.items() if var.get()]
        if self.other_flows_var.get():
            flows_list.extend(OTHER_FLOWS)
        if not flows_list:
            messagebox.showwarning(self._t("warn_no_flow_title"), self._t("warn_no_flow"))
            return None
        all_selected = len(flows_list) == len(PRIMARY_FLOW_CODES) + len(OTHER_FLOWS)
        return planner.QueryConfig(
            freq=freq, date_from=date_from, date_to=date_to, hs_level=hs_level, custom_codes=tuple(raw_codes),
            breakdown="plus" if self.plus_var.get() else "classic", reporters=reporters, partners=partners,
            flows=() if all_selected else tuple(flows_list), mots=(), customs=(),
            fields=self.fields_panel.selected_names(),
        )

    def _start_plan(self) -> None:
        if self.busy or self.refs is None or (cfg := self._collect_config()) is None:
            return
        token = self.token_var.get().strip()
        if err := planner.validate_config(cfg, token, self.lang_var.get()):
            messagebox.showwarning(self._t("warn_params_title"), err)
            return
        self.busy = True
        self.run_btn.configure(state="disabled")
        self._set_status("status_planning")
        periods, refs = planner.expand_periods(cfg.freq, cfg.date_from, cfg.date_to), self.refs

        def worker() -> None:
            try:
                datasets = api.fetch_availability(cfg.freq, periods, cfg.reporters)
                plan = planner.build_plan(datasets, cfg, refs.as_split_refs())
                self._ui(lambda: self._on_plan_ready(cfg, plan, token, refs.as_split_refs()))
            except Exception as exc:
                msg = api.format_user_error(exc, self.lang_var.get())
                self._ui(lambda: self._on_plan_error(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ready(
        self, cfg: planner.QueryConfig, plan: planner.PlanEstimate, token: str, split_refs: dict[str, tuple[str, ...]]
    ) -> None:
        self.busy = False
        self.run_btn.configure(state="normal")
        self._set_status("status_plan_done")
        if plan.datasets == 0:
            messagebox.showinfo(self._t("info_no_data_title"), self._t("info_no_data"))
            return
        run_collection_flow(self, cfg, plan, token, split_refs, lang=self.lang_var.get())

    def _on_plan_error(self, message: str) -> None:
        self.busy = False
        self.run_btn.configure(state="normal")
        self._set_status("status_plan_err")
        messagebox.showerror(self._t("err_title"), message)
