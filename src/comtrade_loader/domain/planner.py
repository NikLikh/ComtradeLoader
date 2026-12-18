import math
import re
from dataclasses import dataclass

from comtrade_loader.domain.i18n import tr

MAX_RECORDS = 100_000
DAILY_TOKEN_CALLS = 500
EXCEL_SHEET_LIMIT = 1_000_000
BUCKET_TARGET = 80_000

GRANULARITY_CODES: tuple[str, ...] = ("AG6", "AG4", "AG2", "TOTAL", "ALL")


def granularity_items(lang: str | None = None) -> tuple[tuple[str, str], ...]:
    return tuple((code, tr(f"gran_{code}", lang)) for code in GRANULARITY_CODES)

HS_RATIOS: dict[str, float] = {"TOTAL": 0.02, "AG2": 0.08, "AG4": 0.25, "AG6": 0.65, "ALL": 1.0}


@dataclass(frozen=True, slots=True)
class QueryConfig:
    freq: str
    date_from: int
    date_to: int
    hs_level: str
    custom_codes: tuple[str, ...]
    breakdown: str
    reporters: tuple[str, ...]
    partners: tuple[str, ...]
    flows: tuple[str, ...]
    mots: tuple[str, ...]
    customs: tuple[str, ...]
    fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DatasetInfo:
    reporter: str
    period: int
    edition: str
    total_records: int
    has_mot: bool = False
    has_customs: bool = False
    has_partner2: bool = False


@dataclass(frozen=True, slots=True)
class FetchJob:
    reporter: str
    period: int
    edition: str
    cmd_code: str
    breakdown: str
    partners: tuple[str, ...] | None = None
    flows: tuple[str, ...] | None = None
    mots: tuple[str, ...] | None = None
    customs: tuple[str, ...] | None = None
    partner2: tuple[str, ...] | None = None
    est_rows: int = 0


@dataclass(frozen=True, slots=True)
class PlanEstimate:
    datasets: int
    est_rows: int
    catalog_rows: int
    est_requests: int
    exceeds_daily_limit: bool
    excel_sheets: int
    jobs: list[FetchJob]


def expand_periods(freq: str, date_from: int, date_to: int) -> list[int]:
    if date_from > date_to:
        return []
    if freq == "A":
        return list(range(date_from, date_to + 1))
    out: list[int] = []
    y, m = divmod(date_from, 100)
    end_y, end_m = divmod(date_to, 100)
    while (y, m) <= (end_y, end_m):
        out.append(y * 100 + m)
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def validate_token(token: str, lang: str | None = None) -> str | None:
    clean_tok = token.strip()
    if not clean_tok:
        return tr("err_token_empty", lang)
    if not re.fullmatch(r"[0-9a-fA-F]{32}", clean_tok):
        return tr("err_token_fmt", lang)
    return None


def validate_config(cfg: QueryConfig, token: str, lang: str | None = None) -> str | None:
    if err := validate_token(token, lang):
        return err
    if cfg.date_from > cfg.date_to:
        return tr("err_period_order", lang)
    if not cfg.fields:
        return tr("err_no_fields", lang)
    for code in cfg.custom_codes:
        if code != "TOTAL" and not re.fullmatch(r"\d{2,6}", code):
            return tr("err_bad_hs", lang, code=code)
    return None


def estimate_dataset_rows(ds: DatasetInfo, cfg: QueryConfig, all_partners: int) -> int:
    if ds.total_records <= 0:
        return 0
    if cfg.custom_codes:
        hs_factor = min(1.0, max(0.005, len(cfg.custom_codes) / 5000.0))
    else:
        hs_factor = HS_RATIOS.get(cfg.hs_level, 0.65)
    mode_factor = 0.4 if (cfg.breakdown == "classic" and (ds.has_mot or ds.has_customs or ds.has_partner2)) else 1.0
    partner_factor = 1.0
    if cfg.partners and all_partners > 0:
        base = 0.08 if "0" in cfg.partners else 0.0
        partner_factor = min(1.0, max(0.01, base + len(cfg.partners) / all_partners))
    flow_factor = min(1.0, max(0.15, len(cfg.flows) / 3.0)) if cfg.flows else 1.0
    return max(1, int(ds.total_records * hs_factor * mode_factor * partner_factor * flow_factor))


def _partner_buckets(partners: tuple[str, ...], est_rows: int) -> list[tuple[str, ...]]:
    n_buckets = max(1, math.ceil(est_rows / BUCKET_TARGET))
    if n_buckets == 1 or len(partners) <= 1:
        return [partners]
    ordered = sorted(partners, key=lambda x: int(x) if x.isdigit() else 9999)
    buckets: list[tuple[str, ...]] = []
    if "0" in ordered:
        buckets.append(("0",))
        ordered = [p for p in ordered if p != "0"]
        n_buckets = max(1, n_buckets - 1)
    step = max(1, math.ceil(len(ordered) / n_buckets))
    for i in range(0, len(ordered), step):
        buckets.append(tuple(ordered[i : i + step]))
    return buckets


def build_plan(
    datasets: list[DatasetInfo],
    cfg: QueryConfig,
    refs: dict[str, tuple[str, ...]],
) -> PlanEstimate:
    all_partners = refs.get("partners", ())
    cmd = ",".join(cfg.custom_codes) if cfg.custom_codes else ("" if cfg.hs_level == "ALL" else cfg.hs_level)
    jobs: list[FetchJob] = []
    catalog_rows = 0
    for ds in sorted(datasets, key=lambda d: (-d.period, d.reporter)):
        catalog_rows += ds.total_records
        est = estimate_dataset_rows(ds, cfg, len(all_partners))
        flows = cfg.flows or None
        mots = cfg.mots or None
        customs = cfg.customs or None
        if est <= BUCKET_TARGET:
            jobs.append(
                FetchJob(
                    ds.reporter, ds.period, ds.edition, cmd, cfg.breakdown,
                    partners=cfg.partners or None, flows=flows, mots=mots, customs=customs, est_rows=est,
                )
            )
            continue
        scope_partners = cfg.partners or all_partners
        buckets = _partner_buckets(scope_partners, est)
        per_bucket = max(1, est // len(buckets))
        for bucket in buckets:
            jobs.append(
                FetchJob(
                    ds.reporter, ds.period, ds.edition, cmd, cfg.breakdown,
                    partners=bucket, flows=flows, mots=mots, customs=customs, est_rows=per_bucket,
                )
            )
    est_rows = sum(j.est_rows for j in jobs)
    return PlanEstimate(
        datasets=len(datasets),
        est_rows=est_rows,
        catalog_rows=catalog_rows,
        est_requests=len(jobs),
        exceeds_daily_limit=len(jobs) > DAILY_TOKEN_CALLS,
        excel_sheets=max(1, math.ceil(est_rows / EXCEL_SHEET_LIMIT)),
        jobs=jobs,
    )


def _halve(values: tuple[str, ...]) -> list[tuple[str, ...]]:
    if "0" in values and len(values) > 1:
        rest = tuple(v for v in values if v != "0")
        return [("0",), rest]
    mid = len(values) // 2
    return [values[:mid], values[mid:]]


def split_job(job: FetchJob, refs: dict[str, tuple[str, ...]]) -> list[FetchJob]:
    half_est = max(1, job.est_rows // 2)
    stages = [
        ("partners", job.partners, refs.get("partners", ())),
        ("flows", job.flows, refs.get("flows", ())),
    ]
    if job.breakdown == "plus":
        stages.extend([
            ("mots", job.mots, refs.get("mots", ())),
            ("customs", job.customs, refs.get("customs", ())),
            ("partner2", job.partner2, refs.get("partners", ())),
        ])
    for attr, current, fallback in stages:
        vals = current if current is not None else fallback
        if len(vals) > 1:
            return [
                FetchJob(
                    job.reporter, job.period, job.edition, job.cmd_code, job.breakdown,
                    partners=part if attr == "partners" else job.partners,
                    flows=part if attr == "flows" else job.flows,
                    mots=part if attr == "mots" else job.mots,
                    customs=part if attr == "customs" else job.customs,
                    partner2=part if attr == "partner2" else job.partner2,
                    est_rows=half_est,
                )
                for part in _halve(vals)
            ]
    if "," in job.cmd_code:
        codes = tuple(job.cmd_code.split(","))
        return [
            FetchJob(
                job.reporter, job.period, job.edition, ",".join(part), job.breakdown,
                partners=job.partners, flows=job.flows, mots=job.mots,
                customs=job.customs, partner2=job.partner2, est_rows=half_est,
            )
            for part in _halve(codes)
        ]
    return []


def format_duration(seconds: float, lang: str | None = None) -> str:
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return tr("dur_s", lang, sec=sec)
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return tr("dur_ms", lang, mins=mins, rem=rem)
    hrs, mins = divmod(mins, 60)
    return tr("dur_hm", lang, hrs=hrs, mins=mins)
