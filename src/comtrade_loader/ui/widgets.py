import tkinter as tk
from tkinter import ttk

from comtrade_loader.domain.fields import ALL_FIELD_NAMES, DEFAULT_FIELDS, FIELDS, FieldSpec
from comtrade_loader.domain.i18n import get_lang, tr


class SearchMultiList(ttk.Frame):
    def __init__(self, parent: tk.Misc, height: int = 11, lang: str | None = None) -> None:
        super().__init__(parent)
        self.lang = lang or get_lang()
        self.items: list[tuple[str, str]] = []
        self.visible: list[tuple[str, str]] = []
        self.selected: set[str] = set()
        self._enabled = True
        self.search_var = tk.StringVar()
        self.count_var = tk.StringVar(value=tr("lbl_selected", self.lang, n=0))

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))
        self.search_lbl = ttk.Label(bar, text=tr("lbl_search", self.lang))
        self.search_lbl.pack(side="left", padx=(0, 4))
        self.search_entry = ttk.Entry(bar, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", lambda *_: self._refresh())

        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(wrap, selectmode="multiple", exportselection=False, height=height)
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        foot = ttk.Frame(self)
        foot.pack(fill="x", pady=(4, 0))
        ttk.Label(foot, textvariable=self.count_var).pack(side="left")
        self.clear_btn = ttk.Button(foot, text=tr("btn_clear", self.lang), command=self.clear_selection, width=7)
        self.clear_btn.pack(side="right")

    def apply_lang(self, lang: str) -> None:
        self.lang = lang
        self.search_lbl.configure(text=tr("lbl_search", lang))
        self.clear_btn.configure(text=tr("btn_clear", lang))
        self.count_var.set(tr("lbl_selected", lang, n=len(self.selected)))

    def set_items(self, items: list[tuple[str, str]]) -> None:
        self.items = items
        self._refresh()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        state = "normal" if enabled else "disabled"
        self.listbox.configure(state=state)
        self.search_entry.configure(state=state)
        self.clear_btn.configure(state=state)

    def clear_selection(self) -> None:
        self.selected.clear()
        self._refresh()

    def _on_select(self, _event: tk.Event) -> None:
        cur = set(self.listbox.curselection())
        for idx, (code, _) in enumerate(self.visible):
            if idx in cur:
                self.selected.add(code)
            else:
                self.selected.discard(code)
        self.count_var.set(tr("lbl_selected", self.lang, n=len(self.selected)))

    def _refresh(self) -> None:
        needle = self.search_var.get().strip().lower()
        self.visible = [it for it in self.items if not needle or needle in it[1].lower() or needle == it[0]]
        if not self._enabled:
            self.listbox.configure(state="normal")
        self.listbox.delete(0, "end")
        for idx, (code, label) in enumerate(self.visible):
            self.listbox.insert("end", label)
            if code in self.selected:
                self.listbox.selection_set(idx)
        if not self._enabled:
            self.listbox.configure(state="disabled")
        self.count_var.set(tr("lbl_selected", self.lang, n=len(self.selected)))


class FieldsPanel(ttk.Frame):
    def __init__(self, parent: tk.Misc, lang: str | None = None) -> None:
        super().__init__(parent)
        self.lang = lang or get_lang()
        self.vars = {f.name: tk.BooleanVar(value=f.default) for f in FIELDS}
        self.preset_btns: list[tuple[ttk.Button, str]] = []
        self.field_checks: list[tuple[FieldSpec, ttk.Checkbutton]] = []

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))
        for key, subset, w in (
            ("btn_fields_default", DEFAULT_FIELDS, 9),
            ("btn_fields_all", ALL_FIELD_NAMES, 6),
            ("btn_fields_none", (), 6),
        ):
            btn = ttk.Button(bar, text=tr(key, self.lang), command=lambda s=subset: self.set_selected(s), width=w)
            btn.pack(side="left", padx=1)
            self.preset_btns.append((btn, key))

        canvas = tk.Canvas(self, highlightthickness=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        def on_wheel(ev: tk.Event) -> None:
            canvas.yview_scroll(-int(ev.delta / 120), "units")

        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", on_wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        for spec in FIELDS:
            text = f"{spec.label_for(self.lang)} ({spec.name})"
            chk = ttk.Checkbutton(inner, text=text, variable=self.vars[spec.name])
            chk.pack(anchor="w")
            self.field_checks.append((spec, chk))

    def apply_lang(self, lang: str) -> None:
        self.lang = lang
        for btn, key in self.preset_btns:
            btn.configure(text=tr(key, lang))
        for spec, chk in self.field_checks:
            chk.configure(text=f"{spec.label_for(lang)} ({spec.name})")

    def set_selected(self, names: tuple[str, ...]) -> None:
        picked = set(names)
        for name, var in self.vars.items():
            var.set(name in picked)

    def selected_names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in FIELDS if self.vars[spec.name].get())
