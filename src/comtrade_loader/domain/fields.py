from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldSpec:
    name: str
    label: str
    label_en: str
    kind: str
    default: bool = False

    def label_for(self, lang: str = "ru") -> str:
        return self.label if lang == "ru" else self.label_en


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("period", "Период", "Period", "text", True),
    FieldSpec("refYear", "Год", "Year", "int", False),
    FieldSpec("refMonth", "Месяц", "Month", "int", False),
    FieldSpec("refPeriodId", "ID периода", "Period ID", "text", False),
    FieldSpec("freqCode", "Частота (A/M)", "Frequency (A/M)", "text", False),
    FieldSpec("typeCode", "Тип данных", "Data type", "text", False),
    FieldSpec("reporterCode", "Код отчетчика", "Reporter code", "text", True),
    FieldSpec("reporterISO", "ISO отчетчика", "Reporter ISO", "text", True),
    FieldSpec("reporterDesc", "Страна-отчетчик", "Reporter", "text", True),
    FieldSpec("flowCode", "Код потока", "Flow code", "text", True),
    FieldSpec("flowDesc", "Поток торговли", "Trade flow", "text", True),
    FieldSpec("partnerCode", "Код партнера", "Partner code", "text", True),
    FieldSpec("partnerISO", "ISO партнера", "Partner ISO", "text", True),
    FieldSpec("partnerDesc", "Страна-партнер", "Partner", "text", True),
    FieldSpec("partner2Code", "Код 2-го партнера", "2nd partner code", "text", True),
    FieldSpec("partner2ISO", "ISO 2-го партнера", "2nd partner ISO", "text", False),
    FieldSpec("partner2Desc", "2-й партнер", "2nd partner", "text", True),
    FieldSpec("classificationCode", "Редакция HS", "HS edition", "text", False),
    FieldSpec("classificationSearchCode", "Классификатор", "Classification", "text", False),
    FieldSpec("isOriginalClassification", "Исходный классификатор", "Original classification", "bool", False),
    FieldSpec("cmdCode", "Код товара (HS)", "Commodity code (HS)", "text", True),
    FieldSpec("cmdDesc", "Описание товара", "Commodity description", "text", True),
    FieldSpec("aggrLevel", "Уровень агрегации", "Aggregation level", "int", False),
    FieldSpec("isLeaf", "Конечный код", "Leaf code", "bool", False),
    FieldSpec("motCode", "Код транспорта", "Transport code", "text", True),
    FieldSpec("motDesc", "Вид транспорта", "Mode of transport", "text", True),
    FieldSpec("customsCode", "Код тамож. режима", "Customs code", "text", True),
    FieldSpec("customsDesc", "Таможенный режим", "Customs procedure", "text", True),
    FieldSpec("mosCode", "Код поставки (MOS)", "Mode of supply (MOS)", "text", False),
    FieldSpec("primaryValue", "Стоимость (USD)", "Value (USD)", "float", True),
    FieldSpec("cifvalue", "Стоимость CIF (USD)", "CIF value (USD)", "float", False),
    FieldSpec("fobvalue", "Стоимость FOB (USD)", "FOB value (USD)", "float", False),
    FieldSpec("netWgt", "Масса нетто (кг)", "Net weight (kg)", "float", True),
    FieldSpec("isNetWgtEstimated", "Нетто оценка", "Net weight est.", "bool", False),
    FieldSpec("grossWgt", "Масса брутто (кг)", "Gross weight (kg)", "float", False),
    FieldSpec("isGrossWgtEstimated", "Брутто оценка", "Gross weight est.", "bool", False),
    FieldSpec("qty", "Количество", "Quantity", "float", True),
    FieldSpec("qtyUnitCode", "Код ед. изм.", "Qty unit code", "int", False),
    FieldSpec("qtyUnitAbbr", "Ед. измерения", "Qty unit", "text", True),
    FieldSpec("isQtyEstimated", "Количество оценка", "Quantity est.", "bool", False),
    FieldSpec("altQty", "Доп. количество", "Alt. quantity", "float", False),
    FieldSpec("altQtyUnitCode", "Код доп. ед. изм.", "Alt. unit code", "int", False),
    FieldSpec("altQtyUnitAbbr", "Доп. ед. изм.", "Alt. unit", "text", False),
    FieldSpec("isAltQtyEstimated", "Доп. кол-во оценка", "Alt. quantity est.", "bool", False),
    FieldSpec("legacyEstimationFlag", "Флаг оценки", "Estimation flag", "int", False),
    FieldSpec("isReported", "Опубликовано страной", "Reported", "bool", False),
    FieldSpec("isAggregate", "Агрегат", "Aggregate", "bool", False),
)

FIELD_BY_NAME: dict[str, FieldSpec] = {f.name: f for f in FIELDS}
DEFAULT_FIELDS: tuple[str, ...] = tuple(f.name for f in FIELDS if f.default)
ALL_FIELD_NAMES: tuple[str, ...] = tuple(f.name for f in FIELDS)

DESC_FIELDS: frozenset[str] = frozenset({
    "reporterISO", "reporterDesc", "flowDesc", "partnerISO", "partnerDesc",
    "partner2ISO", "partner2Desc", "cmdDesc", "customsDesc", "motDesc",
    "qtyUnitAbbr", "altQtyUnitAbbr",
})


def needs_descriptions(selected: tuple[str, ...]) -> bool:
    return bool(DESC_FIELDS.intersection(selected))


def convert_cell(value: str, kind: str) -> str | int | float | bool | None:
    if value == "":
        return None
    if kind == "text":
        return value
    if kind == "int":
        try:
            return int(float(value))
        except ValueError:
            return value
    if kind == "float":
        try:
            return float(value)
        except ValueError:
            return value
    if kind == "bool":
        return value.lower() in ("true", "1")
    return value
