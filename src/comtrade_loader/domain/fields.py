from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldSpec:
    name: str
    label: str
    kind: str
    default: bool = False


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("period", "Период", "text", True),
    FieldSpec("refYear", "Год", "int", False),
    FieldSpec("refMonth", "Месяц", "int", False),
    FieldSpec("refPeriodId", "ID периода", "text", False),
    FieldSpec("freqCode", "Частота (A/M)", "text", False),
    FieldSpec("typeCode", "Тип данных", "text", False),
    FieldSpec("reporterCode", "Код отчетчика", "text", True),
    FieldSpec("reporterISO", "ISO отчетчика", "text", True),
    FieldSpec("reporterDesc", "Страна-отчетчик", "text", True),
    FieldSpec("flowCode", "Код потока", "text", True),
    FieldSpec("flowDesc", "Поток торговли", "text", True),
    FieldSpec("partnerCode", "Код партнера", "text", True),
    FieldSpec("partnerISO", "ISO партнера", "text", True),
    FieldSpec("partnerDesc", "Страна-партнер", "text", True),
    FieldSpec("partner2Code", "Код 2-го партнера", "text", True),
    FieldSpec("partner2ISO", "ISO 2-го партнера", "text", False),
    FieldSpec("partner2Desc", "2-й партнер", "text", True),
    FieldSpec("classificationCode", "Редакция HS", "text", False),
    FieldSpec("classificationSearchCode", "Классификатор", "text", False),
    FieldSpec("isOriginalClassification", "Исходный классификатор", "bool", False),
    FieldSpec("cmdCode", "Код товара (HS)", "text", True),
    FieldSpec("cmdDesc", "Описание товара", "text", True),
    FieldSpec("aggrLevel", "Уровень агрегации", "int", False),
    FieldSpec("isLeaf", "Конечный код", "bool", False),
    FieldSpec("motCode", "Код транспорта", "text", True),
    FieldSpec("motDesc", "Вид транспорта", "text", True),
    FieldSpec("customsCode", "Код тамож. режима", "text", True),
    FieldSpec("customsDesc", "Таможенный режим", "text", True),
    FieldSpec("mosCode", "Код поставки (MOS)", "text", False),
    FieldSpec("primaryValue", "Стоимость (USD)", "float", True),
    FieldSpec("cifvalue", "Стоимость CIF (USD)", "float", False),
    FieldSpec("fobvalue", "Стоимость FOB (USD)", "float", False),
    FieldSpec("netWgt", "Масса нетто (кг)", "float", True),
    FieldSpec("isNetWgtEstimated", "Нетто оценка", "bool", False),
    FieldSpec("grossWgt", "Масса брутто (кг)", "float", False),
    FieldSpec("isGrossWgtEstimated", "Брутто оценка", "bool", False),
    FieldSpec("qty", "Количество", "float", True),
    FieldSpec("qtyUnitCode", "Код ед. изм.", "int", False),
    FieldSpec("qtyUnitAbbr", "Ед. измерения", "text", True),
    FieldSpec("isQtyEstimated", "Количество оценка", "bool", False),
    FieldSpec("altQty", "Доп. количество", "float", False),
    FieldSpec("altQtyUnitCode", "Код доп. ед. изм.", "int", False),
    FieldSpec("altQtyUnitAbbr", "Доп. ед. изм.", "text", False),
    FieldSpec("isAltQtyEstimated", "Доп. кол-во оценка", "bool", False),
    FieldSpec("legacyEstimationFlag", "Флаг оценки", "int", False),
    FieldSpec("isReported", "Опубликовано страной", "bool", False),
    FieldSpec("isAggregate", "Агрегат", "bool", False),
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
