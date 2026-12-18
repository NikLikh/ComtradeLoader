import contextlib
import csv
import gzip
import http.client
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from comtrade_loader.domain.fields import FIELD_BY_NAME, convert_cell, needs_descriptions
from comtrade_loader.domain.i18n import SUPPORTED_LANGS, detect_lang, tr
from comtrade_loader.domain.planner import MAX_RECORDS, DatasetInfo, FetchJob

API_BASE = "https://comtradeapi.un.org/"
CACHE_TTL = 7 * 86400
MIN_INTERVAL = 1.05
USER_AGENT = "ComtradeLoader/0.1.2"


class ApiAuthError(RuntimeError):
    pass


class ApiQuotaError(RuntimeError):
    pass


class TooManyRecordsError(RuntimeError):
    pass


def format_user_error(err: Exception, lang: str | None = None) -> str:
    if isinstance(err, (ApiAuthError, ApiQuotaError, TooManyRecordsError)):
        return str(err)
    if isinstance(err, PermissionError):
        return tr("err_excel_perm", lang)
    if isinstance(err, TimeoutError):
        return tr("err_timeout", lang)
    if isinstance(err, (urllib.error.URLError, http.client.HTTPException, OSError)):
        return tr("err_net", lang)
    text = str(err).strip().splitlines()[0] if str(err).strip() else tr("err_unexpected", lang)
    return text[:140]


@dataclass(frozen=True, slots=True)
class ReferenceData:
    reporters: list[tuple[str, str]]
    partners: list[tuple[str, str]]
    flows: list[tuple[str, str]]
    mots: tuple[str, ...]
    customs: tuple[str, ...]

    def as_split_refs(self) -> dict[str, tuple[str, ...]]:
        return {
            "partners": tuple(code for code, _ in self.partners),
            "flows": tuple(code for code, _ in self.flows),
            "mots": self.mots,
            "customs": self.customs,
        }


def cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / "ComtradeLoader" / "cache" if base else Path.home() / ".cache" / "ComtradeLoader"
    root.mkdir(parents=True, exist_ok=True)
    return root


def load_lang_pref() -> str:
    with contextlib.suppress(OSError):
        val = (cache_dir().parent / "lang.txt").read_text(encoding="utf-8").strip().lower()
        if val in SUPPORTED_LANGS:
            return val
    return detect_lang()


def save_lang_pref(lang: str) -> None:
    if lang in SUPPORTED_LANGS:
        with contextlib.suppress(OSError):
            (cache_dir().parent / "lang.txt").write_text(lang, encoding="utf-8")


def _retry_delay(msg: str, headers: Any, default: float) -> float:
    ra = headers.get("Retry-After", "") if headers else ""
    if ra.isdigit():
        return float(int(ra) + 1)
    if match := re.search(r"try again in\s+(\d+)\s+second", msg, re.IGNORECASE):
        return float(int(match.group(1)) + 1)
    return default


def _handle_http_error(err: urllib.error.HTTPError, attempt: int) -> float | None:
    raw = err.read(1000).decode("utf-8", errors="replace")
    if err.code == 401:
        raise ApiAuthError(tr("err_auth")) from err
    if err.code == 403:
        if "quota" in raw.lower():
            wait_match = re.search(r"\d+:\d{2}:\d{2}", raw)
            hint = tr("err_quota_hint", wait=wait_match.group(0)) if wait_match else ""
            raise ApiQuotaError(tr("err_quota", hint=hint)) from err
        raise ApiAuthError(tr("err_forbidden")) from err
    if err.code == 429 and attempt < 2:
        return min(30.0, _retry_delay(raw, err.headers, 3.0))
    if err.code in (500, 502, 503, 504) and attempt < 2:
        return 1.5 * (attempt + 1)
    raise RuntimeError(tr("err_http", code=err.code)) from err


def _request_bytes(endpoint: str, token: str | None = None, timeout: float = 60.0) -> tuple[Any, bytes]:
    headers = {"Accept-Encoding": "gzip", "User-Agent": USER_AGENT}
    if token:
        headers["Ocp-Apim-Subscription-Key"] = token
    url = API_BASE + endpoint
    for attempt in range(3):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    body = gzip.decompress(body)
                return resp.headers, body
        except urllib.error.HTTPError as err:
            delay = _handle_http_error(err, attempt)
            if delay is not None:
                time.sleep(delay)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as err:
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(tr("err_net")) from err
    raise RuntimeError(tr("err_net"))


def _fetch_reference(name: str) -> list[dict[str, Any]]:
    path = cache_dir() / f"{name}.json.gz"
    if not path.is_file() or time.time() - path.stat().st_mtime > CACHE_TTL:
        try:
            _, body = _request_bytes(f"files/v1/app/reference/{name}.json", timeout=30.0)
            payload = json.loads(body.decode("utf-8-sig"))
            rows = payload.get("results", payload) if isinstance(payload, dict) else payload
            tmp = path.with_suffix(".part")
            with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as fh:
                json.dump(rows, fh, separators=(",", ":"))
            os.replace(tmp, path)
        except Exception:
            if not path.is_file():
                raise
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def load_references() -> ReferenceData:
    rep_rows = _fetch_reference("Reporters")
    part_rows = _fetch_reference("partnerAreas")
    flow_rows = _fetch_reference("tradeRegimes")
    mot_rows = _fetch_reference("ModeOfTransportCodes")
    cust_rows = _fetch_reference("CustomsCodes")

    reporters = sorted(
        [
            (str(r["id"]), f"{r['text']} ({r.get('reporterCodeIsoAlpha3') or r['id']})")
            for r in rep_rows
            if str(r.get("id", "")).isdigit() and int(r["id"]) > 0
        ],
        key=lambda item: item[1],
    )
    partners_raw = [
        (str(r["id"]), f"{r['text']} ({r.get('PartnerCodeIsoAlpha3') or r['id']})")
        for r in part_rows
        if str(r.get("id", "")).isdigit() and int(r["id"]) >= 0
    ]
    partners = sorted(partners_raw, key=lambda item: (0 if item[0] == "0" else 1, item[1]))
    flows = [(str(r["id"]), str(r["text"])) for r in flow_rows if r.get("id")]
    mots = tuple(sorted({str(r["id"]) for r in mot_rows if str(r.get("id", "")).lstrip("-").isdigit()}, key=int))
    customs = tuple(sorted({str(r["id"]) for r in cust_rows if r.get("id")}))
    return ReferenceData(reporters=reporters, partners=partners, flows=flows, mots=mots, customs=customs)


def fetch_availability(freq: str, periods: list[int], reporters: tuple[str, ...]) -> list[DatasetInfo]:
    if not periods:
        return []
    period_set = set(periods)
    rep_set = set(reporters)
    seen: dict[tuple[str, int], DatasetInfo] = {}
    rep_chunks: list[tuple[str, ...]] = (
        [reporters[i : i + 80] for i in range(0, len(reporters), 80)] if reporters else [()]
    )
    for rep_chunk in rep_chunks:
        for i in range(0, len(periods), 100):
            q: dict[str, str] = {"period": ",".join(str(p) for p in periods[i : i + 100])}
            if rep_chunk:
                q["reporterCode"] = ",".join(rep_chunk)
            url = f"public/v1/getDA/C/{freq}/HS?" + urllib.parse.urlencode(q, safe=",")
            _, body = _request_bytes(url, timeout=60.0)
            payload = json.loads(body.decode("utf-8-sig"))
            for row in payload.get("data", []):
                if not row.get("isOriginalClassification") or row.get("classificationSearchCode") != "HS":
                    continue
                rep = str(row["reporterCode"])
                per = int(row["period"])
                if per not in period_set or (rep_set and rep not in rep_set):
                    continue
                seen[(rep, per)] = DatasetInfo(
                    reporter=rep,
                    period=per,
                    edition=str(row.get("classificationCode") or "HS"),
                    total_records=int(row.get("totalRecords") or 0),
                    has_mot=bool(row.get("isExtendedMotCode")),
                    has_customs=bool(row.get("isExtendedCustomsCode")),
                    has_partner2=bool(row.get("isExtendedPartner2Code")),
                )
    return list(seen.values())


def parse_csv_rows(body: bytes, fields: tuple[str, ...], headers: Any = None) -> list[list[object]]:
    if headers is not None:
        ctype = (headers.get_content_type() or "").lower()
        if ctype and "csv" not in ctype:
            raise RuntimeError(tr("err_bad_format"))
    if not body.strip():
        return []
    if not body.endswith(b"\n"):
        raise RuntimeError(tr("err_truncated"))
    text = body.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    kinds = [FIELD_BY_NAME[name].kind for name in fields]
    rows: list[list[object]] = []
    for rec in reader:
        rows.append([convert_cell(rec.get(name, "") or "", kind) for name, kind in zip(fields, kinds, strict=True)])
        if len(rows) >= MAX_RECORDS:
            raise TooManyRecordsError(tr("err_max_records"))
    return rows


def fetch_job_rows(job: FetchJob, token: str, fields: tuple[str, ...], freq: str) -> list[list[object]]:
    q: dict[str, str] = {
        "period": str(job.period),
        "reporterCode": job.reporter,
        "breakdownMode": job.breakdown,
        "includeDesc": "true" if needs_descriptions(fields) else "false",
        "maxRecords": str(MAX_RECORDS),
        "format": "csv",
    }
    if job.cmd_code:
        q["cmdCode"] = job.cmd_code
    if job.partners:
        q["partnerCode"] = ",".join(job.partners)
    if job.flows:
        q["flowCode"] = ",".join(job.flows)
    if job.mots:
        q["motCode"] = ",".join(job.mots)
    if job.customs:
        q["customsCode"] = ",".join(job.customs)
    if job.partner2:
        q["partner2Code"] = ",".join(job.partner2)
    endpoint = f"data/v1/get/C/{freq}/HS?" + urllib.parse.urlencode(q, safe=",")
    resp_headers, body = _request_bytes(endpoint, token=token.strip(), timeout=90.0)
    return parse_csv_rows(body, fields, resp_headers)


def verify_token(token: str) -> None:
    endpoint = (
        "data/v1/get/C/A/HS?period=2023&reporterCode=352&partnerCode=0"
        "&flowCode=X&cmdCode=TOTAL&maxRecords=1&includeDesc=false"
    )
    _request_bytes(endpoint, token=token.strip(), timeout=25.0)
