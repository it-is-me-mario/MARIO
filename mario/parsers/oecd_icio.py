"""Read OECD ICIO inter-country tables from local distributions."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
import logging
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd

from mario.log_exc.exceptions import WrongFormat, WrongInput
from mario.log_exc.logger import log_time
from mario.model.conventions import _MASTER_INDEX
from mario.parsers.oecd_rdata import is_flow_file, read_oecd_rdata
from mario.parsers.specs import (
    OECD_ICIO_COMPOUND_REGIONS,
    OECD_ICIO_FACTOR_UNIT,
    OECD_ICIO_FINAL_DEMAND_CODES,
    OECD_ICIO_GHGFP_2025_ROW_REGIONS,
    OECD_ICIO_SATELLITE_PLACEHOLDER,
    OECD_ICIO_SATELLITE_UNIT,
    OECD_ICIO_PYP_URL,
    OECD_ICIO_SOURCE_URL,
)
from mario.utils import rename_index

logger = logging.getLogger(__name__)

_YEAR_FILE_RE = re.compile(
    r"^(?:ICIO(?P<release>\d{4})?[_-]?(?P<basis>CP|PYP)?[_-]?)?"
    r"(?P<year>\d{4})(?:[_-](?P<suffix>SML|REG|EXT|PROJECTED|PYP|CP))?\.csv$",
    re.IGNORECASE,
)
_EXTENDED_RE = re.compile(r"(?:^|[_ .-])EXT(?:$|[_ .-])|extended", flags=re.IGNORECASE)
_REGULAR_RE = re.compile(r"(?:^|[_ .-])(?:REG|SML)(?:$|[_ .-])|regular", flags=re.IGNORECASE)
_TOTAL_LABELS = {"OUT", "TOTAL", "TOT", "OUTPUT", "GO"}
_FINAL_CODES = {*OECD_ICIO_FINAL_DEMAND_CODES, "P33", "FD", "FD_RESIDUAL"}
_ICIO_REGION_AGGREGATES = {
    "CN1": "CHN",
    "CN2": "CHN",
    "MX1": "MEX",
    "MX2": "MEX",
}


@dataclass(frozen=True)
class OECDICIOLayout:
    """A yearly table on disk or inside an ICIO distribution archive."""

    data_path: Path
    year: int
    edition: str | None = None
    price_basis: str = "CP"
    members: tuple[str, ...] = ()
    release: str | None = None
    paired_release: bool = False
    rdata: bool = False
    notes: tuple[str, ...] = ()
    ghgfp_row_regions: tuple[str, ...] = ()

    @property
    def dataset_name(self) -> str:
        suffix = f" {self.edition}" if self.edition else ""
        basis = " PYP" if self.price_basis == "PYP" else ""
        return f"OECD ICIO {self.year}{suffix}{basis}"

    @property
    def price(self) -> None:
        # ICIO CP/PYP identifies the source file, separate from the model price convention.
        return None

    @property
    def source(self) -> str:
        url = OECD_ICIO_PYP_URL if self.paired_release else OECD_ICIO_SOURCE_URL
        release = f" ({self.release} edition)" if self.release else ""
        return f"OECD Inter-Country Input-Output tables{release}: {url}"


def _csv_layout(path: Path, members: tuple[str, ...], *, paired=False) -> OECDICIOLayout | None:
    name = Path(members[-1]).name if members else path.name
    match = _YEAR_FILE_RE.fullmatch(name)
    if match is None:
        return None
    parts = [part for member in reversed(members) for part in reversed(Path(member).parts)]
    parts.extend(reversed(path.parts))
    edition = None
    for part in parts:
        if _EXTENDED_RE.search(part):
            edition = "extended"
            break
        if _REGULAR_RE.search(part):
            edition = "regular"
            break
    basis = (match["basis"] or match["suffix"] or "").upper()
    basis = "PYP" if basis == "PYP" else "CP"
    paired = paired or basis == "PYP" or (match["suffix"] or "").upper() == "PROJECTED"
    release = match["release"]
    if not release:
        for part in parts:
            release_match = re.fullmatch(r"ICIO[_ -]?(20\d{2})", part, re.I)
            if release_match:
                release = release_match[1]
                break
    if paired:
        edition = edition or "regular"
    return OECDICIOLayout(
        data_path=path, year=int(match["year"]), edition=edition, price_basis=basis,
        members=members, release=release, paired_release=paired,
        notes=("OECD ICIO input: " + " / ".join((path.name, *members)),),
    )


def _archive_layouts(path, archive, members=(), *, paired=False, price_basis=None):
    names = archive.namelist()
    paired = paired or any("PYP" in Path(name).name.upper() for name in names)
    for name in names:
        member = Path(name)
        if "__MACOSX" in member.parts or member.name.startswith("._"):
            continue
        chain = (*members, name)
        if member.suffix.lower() == ".csv":
            candidate = _csv_layout(path, chain, paired=paired)
            if candidate:
                yield candidate
        elif not members and member.suffix.lower() == ".zip":
            tokens = re.split(r"[^A-Z]+", member.stem.upper().replace("CURRENTPRICES", "CP"))
            opposite_basis = {"CP": "PYP", "PYP": "CP"}.get(price_basis)
            if opposite_basis in tokens and price_basis not in tokens:
                continue
            with archive.open(name) as inner, ZipFile(inner) as nested:
                yield from _archive_layouts(path, nested, chain, paired=paired)


def detect_oecd_icio_layout(
    path: str | Path, *, year: int | None = None, price_basis: str | None = None,
) -> OECDICIOLayout:
    """Resolve a unique year and price basis across loose and archived tables."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(source)
    basis = price_basis.upper() if isinstance(price_basis, str) else price_basis
    if basis not in (None, "CP", "PYP"):
        raise WrongInput("price_basis should be 'CP' or 'PYP' for ICIO.")
    candidates = []
    paths = source.rglob("*") if source.is_dir() else (source,)
    rdata = False
    for child in paths:
        if not child.is_file() or child.name.startswith("._"):
            continue
        if any(part == "__MACOSX" or part.endswith(".download") for part in child.parts):
            continue
        if is_flow_file(child):
            rdata = True
            continue
        if child.suffix.lower() == ".csv":
            candidate = _csv_layout(child, ())
            if candidate:
                candidates.append(candidate)
        elif child.suffix.lower() == ".zip":
            span = re.search(r"(\d{4})-(\d{4})", child.stem)
            if year is not None and span and not int(span[1]) <= year <= int(span[2]):
                continue
            try:
                with ZipFile(child) as archive:
                    candidates.extend(_archive_layouts(child, archive, price_basis=basis))
            except BadZipFile as exc:
                raise WrongFormat(f"Invalid or incomplete OECD ICIO ZIP: {child}") from exc
    selected = [
        c for c in candidates
        if (year is None or c.year == year) and (basis is None or c.price_basis == basis)
    ]
    if not candidates and rdata and basis != "PYP":
        if year is None:
            raise WrongInput("Specify year when reading OECD ICIO RData time series.")
        return OECDICIOLayout(source, year, rdata=True)
    if len(selected) != 1:
        available = ", ".join(
            f"{c.year} {c.price_basis} ({c.members[-1] if c.members else c.data_path.name})"
            for c in sorted(candidates, key=lambda c: (c.year, c.price_basis))[:12]
        )
        reason = "Multiple ICIO tables match" if selected else "No matching ICIO table"
        raise WrongInput(f"{reason} in {source}. Specify year and price_basis or select one edition's file. "
                         f"Available tables: {available or 'none'}.")
    return selected[0]


@contextmanager
def _open_csv(layout):
    if not layout.members:
        yield layout.data_path
        return
    with ExitStack() as stack:
        stream = layout.data_path
        for member in layout.members:
            archive = stack.enter_context(ZipFile(stream))
            stream = stack.enter_context(archive.open(member))
        yield stream


def _read_oecd_icio_frame(path) -> pd.DataFrame:
    """Read one OECD ICIO csv file into a dense numeric dataframe."""
    log_time(logger, f"Parser: reading OECD ICIO file {getattr(path, 'name', path)}.", "info")
    frame = pd.read_csv(path, index_col=0, low_memory=False)
    frame.index = frame.index.astype(str)
    frame.columns = frame.columns.astype(str)

    missing = int(frame.isna().sum().sum())
    if missing:
        log_time(
            logger,
            f"Parser: OECD ICIO file contains {missing} missing values; filling them with zero.",
            "debug",
        )
    frame = frame.fillna(0.0).astype(float)
    return frame


def _split_regional_code(code: str) -> tuple[str, str]:
    """Split one OECD code into region prefix and item suffix."""
    region, separator, item = code.partition("_")
    if not separator:
        raise WrongFormat(f"Expected an OECD code with a region and an item, got {code!r}.")
    suffix, _, remainder = item.partition("_")
    compound_region = f"{region}_{suffix}"
    if remainder and compound_region in OECD_ICIO_COMPOUND_REGIONS:
        return compound_region, remainder
    return region, item


def _country_first_labels(frame: pd.DataFrame) -> pd.DataFrame:
    """Recognise item_country input by its final-demand codes on the column axis."""
    def has_final_demand(codes):
        return any("_" in code and _split_regional_code(code)[1] in _FINAL_CODES for code in codes)

    if has_final_demand(frame.columns):
        return frame

    def region_first(code):
        item, separator, region = code.rpartition("_")
        if not separator:
            return code
        prefix, _, group = item.rpartition("_")
        compound_region = f"{group}_{region}"
        if prefix and compound_region in OECD_ICIO_COMPOUND_REGIONS:
            return f"{compound_region}_{prefix}"
        return f"{region}_{item}"

    if has_final_demand(map(region_first, frame.columns)):
        return frame.rename(index=region_first, columns=region_first)
    return frame


def _remap_region(code: str, region_map: dict[str, str]) -> str:
    """Replace the region prefix of a regional label."""
    if "_" not in code:
        return code
    region, item = _split_regional_code(code)
    return f"{region_map.get(region, region)}_{item}"


def _aggregate_regions(
    frame: pd.DataFrame, region_map: dict[str, str],
) -> tuple[pd.DataFrame, list[str]]:
    remapped_index = [_remap_region(label, region_map) for label in frame.index]
    remapped_columns = [_remap_region(label, region_map) for label in frame.columns]
    changed_regions = sorted(
        {
            _split_regional_code(original)[0]
            for original, remapped in zip(frame.index, remapped_index)
            if original != remapped
        }
        | {
            _split_regional_code(original)[0]
            for original, remapped in zip(frame.columns, remapped_columns)
            if original != remapped
        }
    )
    if not changed_regions:
        return frame, changed_regions

    aggregated = frame.copy()
    aggregated.index = pd.Index(remapped_index)
    aggregated.columns = pd.Index(remapped_columns)
    aggregated = aggregated.groupby(level=0, sort=False).sum()
    aggregated = aggregated.T.groupby(level=0, sort=False).sum().T
    return aggregated, changed_regions


def _aggregate_oecd_icio_split_regions(frame, layout):
    """Aggregate OECD split-country labels such as CN1/CN2 and MX1/MX2."""
    aggregated, changed_regions = _aggregate_regions(frame, _ICIO_REGION_AGGREGATES)
    if not changed_regions:
        return frame, layout

    notes = list(layout.notes)
    notes.append(
        "OECD ICIO split-country labels CN1/CN2 and MX1/MX2 were aggregated into CHN and MEX."
    )
    log_time(
        logger,
        (
            "Parser: aggregating OECD ICIO split-country regions "
            f"{changed_regions} into their CHN/MEX totals."
        ),
        "info",
    )
    return aggregated, replace(layout, notes=tuple(notes))


def _regional_axis(codes: list[str], *, level_code: str) -> tuple[list[str], list[str], pd.MultiIndex]:
    """Build the canonical MARIO axis for OECD sector or final-demand codes."""
    parsed = [_split_regional_code(code) for code in codes]
    regions = [region for region, _ in parsed]
    items = [item for _, item in parsed]
    axis = pd.MultiIndex.from_arrays(
        [
            regions,
            [_MASTER_INDEX[level_code]] * len(parsed),
            items,
        ]
    )
    return regions, items, axis


def _zero_frame(index, columns) -> pd.DataFrame:
    """Allocate a zero-filled dataframe with the given index and columns."""
    return pd.DataFrame(np.zeros((len(index), len(columns))), index=index, columns=columns)


def parse_oecd_icio(
    path: str | Path,
    *,
    year: int | None = None,
    price_basis: str | None = None,
    aggregate_ghgfp_regions: bool = False,
) -> tuple[dict[str, dict[str, pd.DataFrame]], dict[str, dict[str, list[str]]], dict[str, pd.DataFrame], OECDICIOLayout]:
    """Parse one OECD ICIO CSV file into canonical MARIO IOT blocks."""
    layout = detect_oecd_icio_layout(path, year=year, price_basis=price_basis)
    if layout.rdata:
        frame, release = read_oecd_rdata(layout.data_path, layout.year)
        layout = replace(layout, release=release, notes=("OECD ICIO R time-series flow objects.",))
    else:
        with _open_csv(layout) as source:
            frame = _read_oecd_icio_frame(source)
    frame, layout = _aggregate_oecd_icio_split_regions(_country_first_labels(frame), layout)

    all_columns = frame.columns.tolist()
    all_rows = frame.index.tolist()

    sector_columns = [
        code
        for code in all_columns
        if code not in _TOTAL_LABELS and _split_regional_code(code)[1] not in _FINAL_CODES
    ]
    final_demand_columns = [
        code
        for code in all_columns
        if code not in _TOTAL_LABELS and _split_regional_code(code)[1] in _FINAL_CODES
    ]
    tax_rows = [label for label in all_rows if label == "TLS" or label == "TAXSUB" or label.endswith("_TAXSUB")]
    value_added_rows = [label for label in all_rows if label in ("VA", "VALU")]
    factor_set = set(tax_rows + value_added_rows)
    excluded_rows = factor_set | _TOTAL_LABELS
    factor_rows = [label for label in all_rows if label in factor_set]
    sector_rows = [label for label in all_rows if label not in excluded_rows]

    if not sector_columns:
        raise WrongFormat("Could not detect the OECD ICIO inter-industry columns.")
    if not final_demand_columns:
        raise WrongFormat("Could not detect the OECD ICIO final-demand columns.")
    if not tax_rows or len(value_added_rows) != 1:
        raise WrongFormat("Expected product taxes and one value-added row in the OECD ICIO file.")
    if len(sector_rows) != len(set(sector_rows)) or len(sector_columns) != len(set(sector_columns)):
        raise WrongFormat("Repeated industry codes in the OECD ICIO table.")
    if set(sector_rows) != set(sector_columns):
        raise WrongFormat(
            "OECD ICIO sector rows and sector columns do not describe the same regional-sector axis."
        )

    if aggregate_ghgfp_regions:
        regions = {_split_regional_code(code)[0] for code in sector_rows}
        ghgfp_row_regions = tuple(sorted(regions & OECD_ICIO_GHGFP_2025_ROW_REGIONS))
        if ghgfp_row_regions:
            if "ROW" not in regions:
                raise WrongInput("Aggregating ICIO to the GHGFP 2025 geography requires an existing ROW region.")
            region_map = dict.fromkeys(ghgfp_row_regions, "ROW")
            frame, _ = _aggregate_regions(frame, region_map)
            sector_rows = list(dict.fromkeys(_remap_region(code, region_map) for code in sector_rows))
            final_demand_columns = list(dict.fromkeys(
                _remap_region(code, region_map) for code in final_demand_columns
            ))
            factor_rows = list(dict.fromkeys(_remap_region(code, region_map) for code in factor_rows))
            note = f"OECD ICIO regions folded into ROW for GHGFP 2025: {', '.join(ghgfp_row_regions)}."
            layout = replace(
                layout, notes=(*layout.notes, note), ghgfp_row_regions=ghgfp_row_regions,
            )

    # Align rows and columns on one shared sector ordering so downstream
    # computations see a square Z block with a deterministic axis order.
    sector_codes = sector_rows
    sector_columns = sector_rows

    _, sector_items, sector_axis = _regional_axis(sector_codes, level_code="s")
    _, final_demand_items, final_demand_axis = _regional_axis(
        final_demand_columns,
        level_code="n",
    )
    factor_axis = pd.Index(factor_rows, name=None)
    satellite_axis = pd.Index([OECD_ICIO_SATELLITE_PLACEHOLDER], name=None)

    Z = frame.loc[sector_codes, sector_columns].copy()
    Z.index = sector_axis
    Z.columns = sector_axis

    Y = frame.loc[sector_codes, final_demand_columns].copy()
    Y.index = sector_axis
    Y.columns = final_demand_axis

    V = frame.loc[factor_rows, sector_columns].copy()
    V.index = factor_axis
    V.columns = sector_axis

    E = _zero_frame(satellite_axis, sector_axis)
    EY = _zero_frame(satellite_axis, final_demand_axis)

    region_codes = list(dict.fromkeys(region for region, _ in map(_split_regional_code, sector_codes)))
    final_demand_codes = list(dict.fromkeys(final_demand_items))

    matrices = {"baseline": {"Z": Z, "Y": Y, "V": V, "E": E, "EY": EY}}
    units = {
        _MASTER_INDEX["s"]: pd.DataFrame(
            {"unit": [OECD_ICIO_FACTOR_UNIT] * len(dict.fromkeys(sector_items))},
            index=pd.Index(list(dict.fromkeys(sector_items)), name=None),
        ),
        _MASTER_INDEX["f"]: pd.DataFrame(
            {"unit": [OECD_ICIO_FACTOR_UNIT] * len(factor_axis)},
            index=factor_axis,
        ),
        _MASTER_INDEX["k"]: pd.DataFrame(
            {"unit": [OECD_ICIO_SATELLITE_UNIT]},
            index=satellite_axis,
        ),
    }
    indeces = {
        "r": {"main": region_codes},
        "s": {"main": list(dict.fromkeys(sector_items))},
        "f": {"main": list(factor_axis)},
        "k": {"main": list(satellite_axis)},
        "n": {"main": final_demand_codes},
    }

    rename_index(matrices["baseline"])
    log_time(
        logger,
        (
            "Parser: OECD ICIO parsed with "
            f"{len(region_codes)} sector regions, "
            f"{len(indeces['s']['main'])} sectors, "
            f"{len(final_demand_axis)} final-demand columns and "
            f"{len(factor_axis)} factor rows."
        ),
        "info",
    )
    return matrices, indeces, units, layout
