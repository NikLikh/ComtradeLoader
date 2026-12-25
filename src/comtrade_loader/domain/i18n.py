import locale

SUPPORTED_LANGS = ("ru", "en")
TEXTS = {
    "app_title": ("ComtradeLoader - выгрузка в Excel", "ComtradeLoader - Excel export"),
    "frame_token": ("Ключ API UN Comtrade", "UN Comtrade API key"),
    "btn_paste": ("Вставить", "Paste"),
    "btn_show": ("Показать", "Show"),
    "btn_hide": ("Скрыть", "Hide"),
    "btn_verify": ("Проверить", "Verify"),
    "token_checking": ("Проверка...", "Checking..."),
    "token_ok": ("Ключ действителен", "Key is valid"),
    "frame_params": ("Период и товары", "Period and commodities"),
    "freq_m": ("По месяцам", "Monthly"),
    "freq_a": ("По годам", "Annual"),
    "lbl_from": ("С", "From"),
    "lbl_to": ("по", "to"),
    "lbl_gran": ("Уровень HS", "HS level"),
    "lbl_hs": ("Коды HS через запятую", "HS codes (comma-separated)"),
    "chk_plus": ("Второй партнёр, транспорт и таможенная процедура", "Second partner, transport and customs procedure"),
    "gran_AG6": ("Товары (HS6)", "6-digit commodities (HS6)"),
    "gran_AG4": ("Позиции (HS4)", "4-digit headings (HS4)"),
    "gran_AG2": ("Группы (HS2)", "2-digit chapters (HS2)"),
    "gran_TOTAL": ("Итоги (TOTAL)", "Totals (TOTAL)"),
    "gran_ALL": ("Все уровни", "All levels"),
    "frame_flows": ("Торговые потоки", "Trade flows"),
    "flow_M": ("Импорт (M)", "Imports (M)"),
    "flow_X": ("Экспорт (X)", "Exports (X)"),
    "flow_RX": ("Реэкспорт (RX)", "Re-exports (RX)"),
    "flow_RM": ("Реимпорт (RM)", "Re-imports (RM)"),
    "flow_other": ("Прочие (DX, FM, переработка)", "Other (DX, FM, processing)"),
    "frame_reporters": ("Страны, подавшие данные", "Reporting countries"),
    "chk_all_reporters": ("Все страны", "All countries"),
    "frame_partners": ("Страны-партнёры", "Trading partners"),
    "part_all": ("Все", "All"),
    "part_world": ("Мир (0)", "World (0)"),
    "part_custom": ("Выбрать", "Select"),
    "frame_fields": ("Столбцы Excel ({n})", "Excel columns ({n})"),
    "lbl_search": ("Поиск", "Search"),
    "btn_clear": ("Сброс", "Clear"),
    "lbl_selected": ("Выбрано: {n}", "Selected: {n}"),
    "btn_fields_default": ("Основные", "Default"),
    "btn_fields_all": ("Все", "All"),
    "btn_fields_none": ("Снять", "None"),
    "btn_retry": ("Повторить", "Retry"),
    "btn_run": ("Рассчитать объём", "Estimate"),
    "status_loading_refs": ("Загружаются справочники...", "Loading reference data..."),
    "status_planning": ("Проверяем объём выгрузки...", "Estimating download size..."),
    "warn_no_reporter": ("Выберите одну или несколько стран.", "Select at least one reporting country."),
    "warn_no_partner": ("Выберите партнёра, \"Все\" или \"Мир (0)\".", "Select a partner, All or World (0)."),
    "warn_no_flow": ("Отметьте хотя бы один торговый поток.", "Select at least one trade flow."),
    "warn_params_title": ("Проверьте параметры", "Check parameters"),
    "info_no_data_title": ("Данных нет", "No data"),
    "info_no_data": ("Нет данных для этих стран и дат.", "No data for these countries and dates."),
    "err_title": ("Ошибка", "Error"),
    "err_token_empty": ("Введите ключ API.", "Enter your API key."),
    "err_token_fmt": ("Ключ должен содержать 32 символа (0-9, A-F).", "Enter a 32-character key (0-9, A-F)."),
    "err_period_order": ("Конец периода раньше начала.", "The end date is before the start date."),
    "err_no_fields": ("Выберите хотя бы один столбец.", "Select at least one column."),
    "err_bad_hs": (
        "Проверьте код HS {code}. Допустимы 2-6 цифр или TOTAL.",
        "Invalid HS code {code}. Use 2-6 digits or TOTAL.",
    ),
    "err_auth": ("UN Comtrade не принял ключ.", "UN Comtrade rejected the API key."),
    "err_quota": ("Дневной лимит запросов исчерпан{hint}.", "Daily request limit reached{hint}."),
    "err_quota_hint": (" (сброс через {wait})", " (resets in {wait})"),
    "err_forbidden": ("Нет доступа. Проверьте ключ API.", "Access denied. Check your API key."),
    "err_http": ("Ошибка UN Comtrade (HTTP {code}).", "UN Comtrade error (HTTP {code})."),
    "err_net": (
        "Нет ответа от UN Comtrade. Проверьте сеть и повторите.",
        "No response from UN Comtrade. Check your connection.",
    ),
    "err_timeout": ("UN Comtrade не ответил вовремя. Повторите запрос.", "UN Comtrade timed out. Try again."),
    "err_excel_perm": (
        "Нет доступа к файлу Excel. Закройте файл или выберите другую папку.",
        "Cannot write Excel file. Close it or choose another folder.",
    ),
    "err_unexpected": ("Непредвиденная ошибка.", "Unexpected error."),
    "err_bad_format": (
        "UN Comtrade вернул данные в другом формате. Ожидался CSV.",
        "Expected a CSV response from UN Comtrade.",
    ),
    "err_truncated": ("Загрузка CSV прервалась. Повторите запрос.", "Incomplete CSV response. Try again."),
    "err_max_records": ("Достигнут лимит строк на запрос.", "Response reached the row limit."),
    "confirm_title": ("Параметры выгрузки", "Download estimate"),
    "confirm_datasets": ("Наборов данных", "Datasets"),
    "confirm_rows": ("Строк в выгрузке", "Estimated rows"),
    "confirm_rows_val": ("~{est} (в каталоге {cat})", "~{est} ({cat} in catalog)"),
    "confirm_requests": ("Запросов к API", "API requests"),
    "confirm_limit": ("Бесплатный ключ", "Free plan"),
    "confirm_limit_val": (
        "{calls} запросов в день, до {recs} строк за запрос",
        "{calls} requests/day, up to {recs} rows each",
    ),
    "confirm_sheets": ("Листов Excel", "Excel sheets"),
    "confirm_file": ("Сохранить в", "Save to"),
    "confirm_save_title": ("Сохранить файл Excel", "Save Excel file"),
    "btn_change": ("Изменить...", "Change..."),
    "confirm_quota_warn": (
        "Нужно около {req} запросов. Лимит - {limit} в день. При остановке загруженные строки сохранятся.",
        "About {req} requests needed. The daily limit is {limit}. Rows downloaded before the limit will be saved.",
    ),
    "btn_cancel": ("Отмена", "Cancel"),
    "btn_start": ("Скачать", "Download"),
    "prog_title": ("Выгрузка из UN Comtrade", "UN Comtrade download"),
    "prog_rows_val": ("{cur} из ~{est}", "{cur} of ~{est}"),
    "prog_preparing": ("Подготовка выгрузки...", "Preparing download..."),
    "prog_m_rows": ("Загружено строк", "Rows downloaded"),
    "prog_m_rem": ("Осталось запросов", "Requests left"),
    "prog_m_sec": ("Время на запрос", "Time per request"),
    "prog_m_eta": ("Осталось времени", "Time remaining"),
    "btn_open_folder": ("Открыть папку", "Open folder"),
    "btn_stop_save": ("Остановить и сохранить", "Stop and save"),
    "btn_close": ("Закрыть", "Close"),
    "prog_stopping": ("Файл сохранится после текущего запроса.", "Saving after the current request..."),
    "prog_fetching": ("Код страны {reporter}, период {period}", "Reporter {reporter}, period {period}"),
    "prog_nosplit": ("Достигнут лимит строк. Выберите меньше товаров.", "Row limit reached. Select fewer items."),
    "prog_saving": ("Сохранение файла...", "Saving workbook..."),
    "prog_stopped": ("Загрузка остановлена.", "Download stopped."),
    "prog_sec_val": ("{sec:.1f} с", "{sec:.1f} s"),
    "prog_saved": ("{prefix}Строк в файле: {rows}.\n{path}", "{prefix}Rows saved: {rows}.\n{path}"),
    "prog_empty": ("По выбранным параметрам данных нет.", "No matching records."),
    "dur_s": ("{sec} с", "{sec} s"),
    "dur_ms": ("{mins} мин {rem:02d} с", "{mins} min {rem:02d} s"),
    "dur_hm": ("{hrs} ч {mins:02d} мин", "{hrs} h {mins:02d} min"),
    "sheet_name": ("Данные", "Data"),
}
_CURRENT_LANG = "ru"


def detect_lang() -> str:
    loc = (locale.getlocale()[0] or "").lower()
    return "ru" if loc.startswith(("ru", "russian")) else "en"


def get_lang() -> str:
    return _CURRENT_LANG


def set_lang(lang: str) -> str:
    global _CURRENT_LANG
    _CURRENT_LANG = lang if lang in SUPPORTED_LANGS else "en"
    return _CURRENT_LANG


def tr(key: str, lang: str | None = None, **kwargs: object) -> str:
    ru, en = TEXTS[key]
    text = ru if (lang or _CURRENT_LANG) == "ru" else en
    return text.format(**kwargs) if kwargs else text
