"""Read the public OECD GHGFP industry Scope 1 account for one ICIO year."""

from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from mario.database_profiles.ghg import ghg_account_label
from mario.log_exc.exceptions import WrongFormat, WrongInput
from mario.parsers.specs import OECD_ICIO_GHGFP_2025_ROW_REGIONS, OECD_SDMX_BASE_URL


_IPCC_REPORT = "AR5"
_TIME_HORIZON = 100
OECD_GHG_ACCOUNT = ghg_account_label(_IPCC_REPORT, _TIME_HORIZON)
OECD_GHG_UNIT = "kt CO2e"
_DATAFLOW = "OECD.STI.PIE,DSD_ICIO_GHG_SCOPE_2025@DF_ICIO_GHG_SCOPE_2025,1.0"
_CSV_DATAFLOW = "OECD.STI.PIE:DSD_ICIO_GHG_SCOPE_2025@DF_ICIO_GHG_SCOPE_2025(1.0)"
_URL = f"{OECD_SDMX_BASE_URL}/{_DATAFLOW}/all"
_ACTIVITY_CODES = {"C241_2431": "C24A", "C242_2432": "C24B", "C30X301": "C302T309"}
_REGION_CODES = {"WXD": "ROW"}
_COLUMNS = {
    "FREQ", "MEASURE", "EMISSIONS_ORIGIN_AREA", "ACTIVITY", "EMISSIONS_SCOPE",
    "UNIT_MEASURE", "TIME_PERIOD", "OBS_VALUE", "UNIT_MULT",
}


def read_oecd_scope1(sector_axis, *, year, path=None, timeout=60):
    """Match annual direct GHG emissions to the parsed ICIO industry axis."""
    if not 1995 <= year <= 2022:
        raise WrongInput(f"OECD GHGFP 2025 covers 1995–2022. Requested ICIO year: {year}.")

    params = {
        "startPeriod": year,
        "endPeriod": year,
        "dimensionAtObservation": "AllDimensions",
        "format": "csvfile",
    }
    if path is None:
        try:
            response = requests.get(
                _URL, params=params, timeout=timeout,
                headers={"User-Agent": "MARIO parser (https://github.com/it-is-me-mario/MARIO)"},
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise WrongInput(
                f"Could not download OECD GHGFP for {year}. "
                f"Supply a local OECD SDMX CSV using ghg_path. {exc}"
            ) from exc
        source = StringIO(response.text)
        input_name = "OECD SDMX API"
    else:
        source = Path(path).expanduser()
        input_name = str(source)
    try:
        frame = pd.read_csv(source, encoding="utf-8-sig")
    except (OSError, ValueError) as exc:
        raise WrongFormat(f"Could not read OECD GHGFP CSV from {input_name}. {exc}") from exc

    frame.columns = frame.columns.str.strip().str.upper()
    if not frame.columns.is_unique or not _COLUMNS.issubset(frame.columns):
        raise WrongFormat(f"Unexpected OECD GHGFP SDMX-CSV columns in {input_name}.")
    if "DATAFLOW" in frame and not frame["DATAFLOW"].eq(_CSV_DATAFLOW).all():
        raise WrongFormat(f"Expected OECD GHGFP 2025 production by scope in {input_name}.")
    observations = frame.loc[
        frame["FREQ"].eq("A")
        & frame["MEASURE"].eq("SCOPE_GHG")
        & frame["EMISSIONS_SCOPE"].eq("S1")
        & pd.to_numeric(frame["TIME_PERIOD"], errors="coerce").eq(year)
    ].copy()
    if observations.empty:
        raise WrongInput(f"OECD GHGFP CSV has no Scope 1 observations for {year}.")

    observations["EMISSIONS_ORIGIN_AREA"] = observations["EMISSIONS_ORIGIN_AREA"].replace(_REGION_CODES)
    observations["ACTIVITY"] = observations["ACTIVITY"].replace(_ACTIVITY_CODES)
    observations = observations.set_index(["EMISSIONS_ORIGIN_AREA", "ACTIVITY"])
    expected = pd.MultiIndex.from_arrays([
        sector_axis.get_level_values(0).map(lambda region: _REGION_CODES.get(region, region)),
        sector_axis.get_level_values(2),
    ])
    if not observations.index.is_unique or not expected.is_unique:
        raise WrongFormat(f"Repeated OECD GHGFP or ICIO industry coordinates for {year}.")
    missing = expected.difference(observations.index)
    extra = observations.index.difference(expected)
    if len(missing) or len(extra):
        regions = expected.get_level_values(0)
        additional = expected[regions.isin(OECD_ICIO_GHGFP_2025_ROW_REGIONS)]
        hint = ""
        if not len(extra) and "ROW" in regions and set(missing) == set(additional):
            hint = (
                " Use an ICIO table with matching geography or set ghg_region_alignment='aggregate_row' "
                "to aggregate the additional ICIO regions into ROW before attaching GHGFP 2025."
            )
        raise WrongInput(
            f"OECD GHGFP and ICIO industry axes differ for {year}. "
            f"Missing GHGFP coordinates: {len(missing)} {missing.tolist()[:5]}. "
            f"Unmatched GHGFP coordinates: {len(extra)} {extra.tolist()[:5]}.{hint}"
        )
    aligned = observations.reindex(expected)
    values = pd.to_numeric(aligned["OBS_VALUE"], errors="coerce").to_numpy(float)
    multipliers = pd.to_numeric(aligned["UNIT_MULT"], errors="coerce").to_numpy(float)
    if (
        not aligned["UNIT_MEASURE"].eq("T_CO2E").all()
        or not np.isfinite(values).all()
        or not np.isfinite(multipliers).all()
        or not np.equal(multipliers, np.trunc(multipliers)).all()
    ):
        raise WrongFormat(f"Invalid OECD GHGFP observations, units or multipliers for {year}.")
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        scale = np.power(10.0, multipliers - 3)
        values = values * scale
    if (scale == 0).any() or not np.isfinite(values).all():
        raise WrongFormat(f"OECD GHGFP observations exceed the numeric range for {year}.")

    account = pd.DataFrame([values], columns=sector_axis, index=[OECD_GHG_ACCOUNT])
    return account, {
        "dataflow": _DATAFLOW,
        "url": _URL,
        "source": input_name,
        "year": year,
        "scope": "S1",
        "ipcc_report": _IPCC_REPORT,
        "time_horizon": _TIME_HORIZON,
        "account": OECD_GHG_ACCOUNT,
        "unit": OECD_GHG_UNIT,
    }
