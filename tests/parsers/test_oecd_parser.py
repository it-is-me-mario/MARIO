from pathlib import Path

import pandas as pd
import pytest
import requests

from mario.log_exc.exceptions import NotImplementable, WrongFormat, WrongInput
from mario.parsers.entrypoints import parse_oecd
from mario.parsers.oecd_sdmx import _read_sdmx_csv, build_oecd_sut_from_frames


def _write_oecd_sample_csv(path: Path, *, year: int, suffix: str = "") -> Path:
    """Write a compact OECD-like ICIO csv fixture."""
    sectors = ["AAA_A01", "AAA_C17_18", "BBB_A01", "BBB_C17_18"]
    final = ["AAA_HFCE", "AAA_GFCF", "BBB_HFCE", "BBB_GFCF"]
    columns = sectors + final + ["OUT"]
    index = sectors + ["TLS", "VA", "OUT"]

    data = pd.DataFrame(0.0, index=index, columns=columns)

    for row_idx, row in enumerate(sectors, start=1):
        for col_idx, col in enumerate(sectors, start=1):
            data.loc[row, col] = row_idx * col_idx
        data.loc[row, "AAA_HFCE"] = row_idx * 10
        data.loc[row, "AAA_GFCF"] = row_idx * 20
        data.loc[row, "BBB_HFCE"] = row_idx * 30
        data.loc[row, "BBB_GFCF"] = row_idx * 40
        data.loc[row, "OUT"] = data.loc[row, sectors + final].sum()

    data.loc["TLS", sectors] = [1.0, 2.0, 3.0, 4.0]
    data.loc["VA", sectors] = [11.0, 12.0, 13.0, 14.0]
    data.loc["OUT", sectors] = data.loc[sectors, sectors].sum(axis=0).values

    target = path / f"{year}{suffix}.csv"
    data.to_csv(target)
    return target


def _write_oecd_split_region_csv(path: Path, *, year: int, suffix: str = "") -> Path:
    """Write one OECD-like ICIO csv fixture with CN/MX split-country labels."""
    sectors = [
        "CHN_A01",
        "CN1_A01",
        "CN2_A01",
        "MEX_A01",
        "MX1_A01",
        "MX2_A01",
    ]
    final = [
        "CHN_HFCE",
        "CN1_HFCE",
        "CN2_HFCE",
        "MEX_HFCE",
        "MX1_HFCE",
        "MX2_HFCE",
    ]
    columns = sectors + final + ["OUT"]
    index = sectors + ["TLS", "VA", "OUT"]

    data = pd.DataFrame(0.0, index=index, columns=columns)

    diagonal_values = {
        "CHN_A01": 10.0,
        "CN1_A01": 1.0,
        "CN2_A01": 2.0,
        "MEX_A01": 20.0,
        "MX1_A01": 3.0,
        "MX2_A01": 4.0,
    }
    final_values = {
        "CHN_HFCE": 50.0,
        "CN1_HFCE": 5.0,
        "CN2_HFCE": 6.0,
        "MEX_HFCE": 60.0,
        "MX1_HFCE": 7.0,
        "MX2_HFCE": 8.0,
    }

    for code in sectors:
        data.loc[code, code] = diagonal_values[code]
        region = code.split("_", 1)[0]
        data.loc[code, f"{region}_HFCE"] = final_values[f"{region}_HFCE"]
        data.loc[code, "OUT"] = data.loc[code, sectors + final].sum()

    data.loc["TLS", sectors] = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    data.loc["VA", sectors] = [11.0, 12.0, 13.0, 14.0, 15.0, 16.0]
    data.loc["OUT", sectors] = data.loc[sectors, sectors].sum(axis=0).values

    target = path / f"{year}{suffix}.csv"
    data.to_csv(target)
    return target


def _write_oecd_total_iot_csv(path: Path, *, country: str, year: int) -> Path:
    """Write a compact OECD national total-table csv fixture."""
    sectors = ["A01", "C10T12"]
    final = ["HFCE", "GFCF", "EXPO", "IMPO"]
    rows = [
        "TTL_A01",
        "TTL_C10T12",
        "IMP_OTHER",
        "TXS_INT_FNL",
        "TTL_INT_FNL",
        "VALU",
        "LABR",
        "OTXS",
        "CFC",
        "NOPS",
        "OUTPUT",
    ]
    columns = sectors + final + ["TOTAL"]
    frame = pd.DataFrame(0.0, index=rows, columns=columns)

    frame.loc["TTL_A01", sectors + final] = [1.0, 2.0, 10.0, 20.0, 5.0, -2.0]
    frame.loc["TTL_C10T12", sectors + final] = [3.0, 4.0, 30.0, 40.0, 6.0, -3.0]
    frame.loc["IMP_OTHER", sectors] = [7.0, 8.0]
    frame.loc["TXS_INT_FNL", sectors] = [1.0, 2.0]
    frame.loc["LABR", sectors] = [11.0, 12.0]
    frame.loc["OTXS", sectors] = [1.0, 1.0]
    frame.loc["CFC", sectors] = [2.0, 3.0]
    frame.loc["NOPS", sectors] = [4.0, 5.0]
    frame.loc["VALU", sectors] = frame.loc[["LABR", "OTXS", "CFC", "NOPS"], sectors].sum(axis=0).values
    frame.loc["TTL_INT_FNL", final] = frame.loc[["TTL_A01", "TTL_C10T12"], final].sum(axis=0).values
    frame.loc["TTL_A01", "TOTAL"] = frame.loc["TTL_A01", sectors + final].sum()
    frame.loc["TTL_C10T12", "TOTAL"] = frame.loc["TTL_C10T12", sectors + final].sum()
    frame.loc["IMP_OTHER", "TOTAL"] = frame.loc["IMP_OTHER", sectors].sum()
    frame.loc["TXS_INT_FNL", "TOTAL"] = frame.loc["TXS_INT_FNL", sectors].sum()
    frame.loc["VALU", "TOTAL"] = frame.loc["VALU", sectors].sum()
    frame.loc["LABR", "TOTAL"] = frame.loc["LABR", sectors].sum()
    frame.loc["OTXS", "TOTAL"] = frame.loc["OTXS", sectors].sum()
    frame.loc["CFC", "TOTAL"] = frame.loc["CFC", sectors].sum()
    frame.loc["NOPS", "TOTAL"] = frame.loc["NOPS", sectors].sum()
    frame.loc["TTL_INT_FNL", "TOTAL"] = frame.loc["TTL_INT_FNL", final].sum()
    frame.loc["OUTPUT", sectors] = frame.loc[
        ["TTL_A01", "TTL_C10T12", "IMP_OTHER", "TXS_INT_FNL", "LABR", "OTXS", "CFC", "NOPS"],
        sectors,
    ].sum(axis=0).values
    frame.loc["OUTPUT", "TOTAL"] = frame.loc["OUTPUT", sectors].sum()

    target = path / f"{country}{year}ttl.csv"
    frame.to_csv(target)
    return target


def _build_oecd_sut_frames():
    """Return compact synthetic OECD SDMX frames for one balanced SUT."""
    supply_rows = []
    for activity, values in {
        "A01": {"CPA08_A01": 15.0, "CPA08_B05": 10.0, "CPA08_O": 10.0},
        "B05": {"CPA08_A01": 5.0, "CPA08_B05": 30.0, "CPA08_O": 10.0},
        "O": {"CPA08_A01": 8.0, "CPA08_B05": 7.0, "CPA08_O": 15.0},
        "A": {"CPA08_A": 0.0},
        "_T": {"_T": 0.0},
    }.items():
        for product, value in values.items():
            supply_rows.append(
                {
                    "TRANSACTION": "P1",
                    "ACTIVITY": activity,
                    "PRODUCT": product,
                    "VALUATION": "B",
                    "PRICE_BASE": "V",
                    "OBS_VALUE": value,
                    "CURRENCY": "XCU",
                }
            )
    for transaction, values in {
        "P7": {"CPA08_A01": 5.0, "CPA08_B05": 6.0, "CPA08_O": 3.0},
        "P33": {"CPA08_A01": 0.0, "CPA08_B05": 0.0, "CPA08_O": 0.0},
        "P7ADJ": {"CPA08_A01": 0.0, "CPA08_B05": 0.0, "CPA08_O": 0.0},
        "D21X31": {"CPA08_A01": 1.0, "CPA08_B05": 1.0, "CPA08_O": 1.0},
        "OTTM": {"CPA08_A01": 1.0, "CPA08_B05": 1.0, "CPA08_O": 1.0},
    }.items():
        for product, value in values.items():
            supply_rows.append(
                {
                    "TRANSACTION": transaction,
                    "ACTIVITY": "_Z",
                    "PRODUCT": product,
                    "VALUATION": "O" if transaction in {"D21X31", "OTTM"} else "B",
                    "PRICE_BASE": "V",
                    "OBS_VALUE": value,
                    "CURRENCY": "XCU",
                }
            )

    use_rows = []
    intermediate = {
        "CPA08_A01": {"A01": 4.0, "B05": 3.0, "O": 1.0},
        "CPA08_B05": {"A01": 5.0, "B05": 10.0, "O": 2.0},
        "CPA08_O": {"A01": 3.0, "B05": 4.0, "O": 2.0},
    }
    for product, activity_map in intermediate.items():
        for activity, value in activity_map.items():
            use_rows.append(
                {
                    "TRANSACTION": "P2",
                    "ACTIVITY": activity,
                    "PRODUCT": product,
                    "PRICE_BASE": "V",
                    "OBS_VALUE": value,
                    "CURRENCY": "XCU",
                }
            )
    final_demand = {
        "P3S14DC": {"CPA08_A01": 10.0, "CPA08_B05": 8.0, "CPA08_O": 12.0},
        "P3S15": {"CPA08_A01": 1.0, "CPA08_B05": 0.0, "CPA08_O": 1.0},
        "P3S13": {"CPA08_A01": 2.0, "CPA08_B05": 1.0, "CPA08_O": 6.0},
        "P51G": {"CPA08_A01": 4.0, "CPA08_B05": 10.0, "CPA08_O": 5.0},
        "P52": {"CPA08_A01": 3.0, "CPA08_B05": 4.0, "CPA08_O": 0.0},
        "P53": {"CPA08_A01": 0.0, "CPA08_B05": 2.0, "CPA08_O": 0.0},
        "P6": {"CPA08_A01": 7.0, "CPA08_B05": 13.0, "CPA08_O": 7.0},
        "P6A": {"CPA08_A01": 0.5, "CPA08_B05": 1.5, "CPA08_O": 0.0},
    }
    for transaction, product_map in final_demand.items():
        for product, value in product_map.items():
            use_rows.append(
                {
                    "TRANSACTION": transaction,
                    "ACTIVITY": "_Z",
                    "PRODUCT": product,
                    "PRICE_BASE": "V",
                    "OBS_VALUE": value,
                    "CURRENCY": "XCU",
                }
            )
    use_rows.extend(
        [
            {"TRANSACTION": "P2", "ACTIVITY": "A", "PRODUCT": "CPA08_A", "PRICE_BASE": "V", "OBS_VALUE": 0.0, "CURRENCY": "XCU"},
            {"TRANSACTION": "P3S14DC", "ACTIVITY": "_Z", "PRODUCT": "CPA08_A", "PRICE_BASE": "V", "OBS_VALUE": 0.0, "CURRENCY": "XCU"},
            {"TRANSACTION": "P2", "ACTIVITY": "_T", "PRODUCT": "_T", "PRICE_BASE": "V", "OBS_VALUE": 0.0, "CURRENCY": "XCU"},
        ]
    )

    useva_rows = []
    for transaction, activity_map in {
        "D1": {"A01": 10.0, "B05": 12.0, "O": 8.0},
        "D29X39": {"A01": 1.0, "B05": 2.0, "O": 3.0},
        "P51C": {"A01": 2.0, "B05": 4.0, "O": 4.0},
        "B2A3N": {"A01": 10.0, "B05": 10.0, "O": 10.0},
    }.items():
        for activity, value in activity_map.items():
            useva_rows.append(
                {
                    "TRANSACTION": transaction,
                    "ACTIVITY": activity,
                    "PRODUCT": "_T",
                    "PRICE_BASE": "V",
                    "OBS_VALUE": value,
                    "CURRENCY": "XCU",
                }
            )

    return (
        pd.DataFrame(supply_rows),
        pd.DataFrame(use_rows),
        pd.DataFrame(useva_rows),
    )


def test_parse_oecd_file_returns_iot_blocks(tmp_path):
    source_dir = tmp_path / "ICIO2025" / "2016-2022_EXT"
    source_dir.mkdir(parents=True)
    source = _write_oecd_sample_csv(source_dir, year=2022)

    database = parse_oecd(path=str(source), calc_all=False)

    assert database.table_type == "IOT"
    assert set(database["baseline"]) == {"E", "EY", "V", "Y", "Z"}
    assert database.meta.name == "OECD ICIO 2022 extended"
    assert "2025 edition" in database.meta.source
    assert database.Z.shape == (4, 4)
    assert database.Y.shape == (4, 4)
    assert database.V.shape == (2, 4)
    assert database.E.shape == (1, 4)
    assert database.EY.shape == (1, 4)
    assert list(database.V.index) == ["TLS", "VA"]
    assert list(database.E.index) == ["-"]
    assert database.get_index("Sector") == ["A01", "C17_18"]
    assert database.get_index("Consumption category") == ["HFCE", "GFCF"]


def test_parse_oecd_directory_requires_year_when_multiple_files(tmp_path):
    source_dir = tmp_path / "2016-2022_EXT"
    source_dir.mkdir()
    _write_oecd_sample_csv(source_dir, year=2021)
    _write_oecd_sample_csv(source_dir, year=2022)

    with pytest.raises(WrongInput):
        parse_oecd(path=str(source_dir), calc_all=False)


def test_parse_oecd_directory_selects_requested_year(tmp_path):
    source_dir = tmp_path / "2016-2022_EXT"
    source_dir.mkdir()
    _write_oecd_sample_csv(source_dir, year=2021)
    _write_oecd_sample_csv(source_dir, year=2022)

    database = parse_oecd(path=str(source_dir), year=2021, calc_all=False)

    assert database.meta.year == 2021
    assert database.meta.name == "OECD ICIO 2021 extended"


def test_parse_oecd_regular_sml_file_is_supported(tmp_path):
    source_dir = tmp_path / "2016-2022_SML"
    source_dir.mkdir()
    source = _write_oecd_sample_csv(source_dir, year=2022, suffix="_SML")

    database = parse_oecd(path=str(source), calc_all=False)

    assert database.table_type == "IOT"
    assert database.meta.year == 2022
    assert database.meta.name == "OECD ICIO 2022 regular"


@pytest.mark.parametrize("item_first", [False, True])
def test_parse_oecd_icio_preserves_compound_regions_and_sector_labels(tmp_path, item_first):
    source_dir = tmp_path / "Extended_2026"
    source_dir.mkdir()
    source = _write_oecd_sample_csv(source_dir, year=2020)
    frame = pd.read_csv(source, index_col=0)

    def encode(label):
        country, separator, item = label.partition("_")
        if not separator:
            return label
        region = {"AAA": "A2_X", "BBB": "E_O"}[country]
        item = "O" if item == "A01" else item
        return f"{item}_{region}" if item_first else f"{region}_{item}"

    frame.rename(index=encode, columns=encode).to_csv(source)
    database = parse_oecd(source, year=2020)

    assert database.get_index("Region") == ["A2_X", "E_O"]
    assert database.get_index("Sector") == ["O", "C17_18"]
    assert database.get_index("Consumption category") == ["HFCE", "GFCF"]
    assert database.Z.index.equals(database.Z.columns)
    industry = ("A2_X", "Sector", "O")
    assert database.Z.loc[industry, ("E_O", "Sector", "C17_18")] == 4.0
    assert database.Y.loc[industry, ("A2_X", "Consumption category", "HFCE")] == 10.0
    assert database.Y.loc[industry, ("E_O", "Consumption category", "GFCF")] == 40.0


def test_parse_oecd_icio_aggregates_split_china_and_mexico_regions(tmp_path):
    source_dir = tmp_path / "2016-2022_EXT"
    source_dir.mkdir()
    source = _write_oecd_split_region_csv(source_dir, year=2022)

    database = parse_oecd(path=str(source), calc_all=False)

    assert database.get_index("Region") == ["CHN", "MEX"]
    assert database.get_index("Sector") == ["A01"]
    assert database.Z.loc[("CHN", "Sector", "A01"), ("CHN", "Sector", "A01")] == 13.0
    assert database.Z.loc[("MEX", "Sector", "A01"), ("MEX", "Sector", "A01")] == 27.0
    assert database.Y.loc[("CHN", "Sector", "A01"), ("CHN", "Consumption category", "HFCE")] == 61.0
    assert database.Y.loc[("MEX", "Sector", "A01"), ("MEX", "Consumption category", "HFCE")] == 75.0
    assert database.V.loc["TLS", ("CHN", "Sector", "A01")] == 6.0
    assert database.V.loc["VA", ("MEX", "Sector", "A01")] == 45.0
    assert any("CN1/CN2" in note and "MX1/MX2" in note for note in database.meta._history)


def test_parse_oecd_national_total_iot(tmp_path):
    source = _write_oecd_total_iot_csv(tmp_path, country="CZE", year=2014)

    database = parse_oecd(path=str(source), dataset="IOT", calc_all=False)

    assert database.table_type == "IOT"
    assert database.meta.year == 2014
    assert database.meta.name == "OECD IOT CZE 2014"
    assert database.Z.shape == (2, 2)
    assert database.Y.shape == (2, 4)
    assert database.V.shape == (6, 2)
    assert database.get_index("Sector") == ["A01", "C10T12"]
    assert database.get_index("Consumption category") == ["HFCE", "GFCF", "EXPO", "IMPO"]
    assert list(database.V.index) == ["IMP_OTHER", "TXS_INT_FNL", "LABR", "OTXS", "CFC", "NOPS"]


def test_parse_oecd_national_iot_rejects_extensions(tmp_path):
    source = _write_oecd_total_iot_csv(tmp_path, country="CZE", year=2014)

    with pytest.raises(NotImplementable, match="economic tables only"):
        parse_oecd(
            path=str(source),
            dataset="IOT",
            add_extensions=True,
            calc_all=False,
        )
    with pytest.raises(WrongInput, match="apply to dataset='ICIO'"):
        parse_oecd(source, dataset="IOT", extensions="ghg")


@pytest.fixture
def oecd_ghg_pair(tmp_path):
    path = _write_oecd_sample_csv(tmp_path, year=2011)
    codes = {
        "AAA_A01": "ROW_C24A", "AAA_C17_18": "ROW_C24B",
        "BBB_A01": "CHN_C24A", "BBB_C17_18": "CHN_C24B",
        "AAA_HFCE": "ROW_HFCE", "AAA_GFCF": "ROW_GFCF",
        "BBB_HFCE": "CHN_HFCE", "BBB_GFCF": "CHN_GFCF",
    }
    table = pd.read_csv(path, index_col=0).rename(index=codes, columns=codes)
    table.to_csv(path)
    target = tmp_path / "ICIO_PYP_2012.csv"
    table.to_csv(target)
    ghg = pd.DataFrame({
        "DATAFLOW": "OECD.STI.PIE:DSD_ICIO_GHG_SCOPE_2025@DF_ICIO_GHG_SCOPE_2025(1.0)",
        "FREQ": "A",
        "MEASURE": "SCOPE_GHG",
        "EMISSIONS_ORIGIN_AREA": ["CHN", "WXD", "CHN", "WXD"],
        "ACTIVITY": ["C242_2432", "C241_2431", "C241_2431", "C242_2432"],
        "EMISSIONS_SCOPE": "S1",
        "UNIT_MEASURE": "T_CO2E",
        "TIME_PERIOD": 2011,
        "UNIT_MULT": [3, 6, 0, 6],
        "OBS_VALUE": [4, 1.25, 2500, 0],
    })
    return path, target, ghg


def test_oecd_icio_ghg_aligns_csv_and_scenario(oecd_ghg_pair, tmp_path):
    path, target, ghg = oecd_ghg_pair
    csv_path = tmp_path / "scope.csv"
    pd.concat([
        ghg,
        ghg.assign(TIME_PERIOD=2012, OBS_VALUE=ghg["OBS_VALUE"] * 2),
        ghg.assign(EMISSIONS_SCOPE="S2", OBS_VALUE=999),
    ]).to_csv(csv_path, index=False)

    db = parse_oecd(path, extensions="ghg", ghg_path=csv_path)
    account = "GHG AR5 GWP-100"
    assert db.get_index("Satellite account") == [account]
    assert db.units["Satellite account"].loc[account, "unit"] == "kt CO2e"
    assert db.E.columns.equals(db.Z.columns)
    assert db.E.loc[account].tolist() == [1250, 0, 2.5, 4]
    assert list(db.EY.index) == [account]
    assert (db.EY == 0).all().all()
    ghg_metadata = db.info["oecd_icio"]["extensions"]["ghg"]
    assert ghg_metadata["scope"] == "S1"
    assert ghg_metadata["ipcc_report"] == "AR5"
    assert ghg_metadata["time_horizon"] == 100

    db.parse_scenario("parse_oecd", target, extensions="ghg", ghg_path=csv_path, new_scenario="pyp")
    pd.testing.assert_frame_equal(db.query("E", scenarios="pyp"), db.E * 2)
    provenance = db.info["scenario_metadata"]["pyp"]["extra"]["oecd_icio"]
    assert provenance["price_basis"] == "PYP"
    assert provenance["extensions"]["ghg"]["year"] == 2012


def test_oecd_icio_ghg_fetches_the_resolved_year(oecd_ghg_pair, monkeypatch):
    path, _, ghg = oecd_ghg_pair

    def get(url, *, params, timeout, headers):
        assert "DF_ICIO_GHG_SCOPE_2025" in url
        assert params["startPeriod"] == params["endPeriod"] == 2011
        assert params["format"] == "csvfile"
        assert timeout == 22
        response = requests.Response()
        response.status_code = 200
        response._content = ghg.to_csv(index=False).encode()
        return response

    monkeypatch.setattr("mario.parsers.oecd_ghg.requests.get", get)
    db = parse_oecd(path, extensions="ghg", timeout=22)
    assert db.E.iloc[0].tolist() == [1250, 0, 2.5, 4]


def test_oecd_icio_ghg_aggregates_economic_axes_before_attaching_published_row(oecd_ghg_pair):
    source, _, ghg = oecd_ghg_pair
    csv_path = source.with_name("scope.csv")
    ghg.to_csv(csv_path, index=False)
    original = pd.read_csv(source, index_col=0)
    additional_industries = ["A2_X_C24A", "A2_X_C24B"]
    extended = original.reindex(
        index=[*original.index, *additional_industries],
        columns=[*original.columns, *additional_industries, "A2_X_HFCE", "A2_X_GFCF"],
        fill_value=0.0,
    )
    extended.loc["A2_X_C24A", "CHN_C24A"] = 11
    extended.loc["CHN_C24A", "A2_X_C24A"] = 12
    extended.loc["A2_X_C24A", "A2_X_HFCE"] = 13
    extended.loc["CHN_C24A", "A2_X_HFCE"] = 14
    extended.loc["VA", "A2_X_C24A"] = 15
    extended.to_csv(source)

    with pytest.raises(WrongInput, match="Missing GHGFP coordinates: 2.*aggregate_row"):
        parse_oecd(source, extensions="ghg", ghg_path=csv_path, ghg_region_alignment="strict")

    options = dict(extensions="ghg", ghg_path=csv_path)
    with pytest.warns(UserWarning, match=r"OECD ICIO aggregated regions into ROW.*\(3 to 2 regions\)"):
        db = parse_oecd(source, **options)
    rest = ("ROW", "Sector", "C24A")
    china = ("CHN", "Sector", "C24A")
    households = ("ROW", "Consumption category", "HFCE")
    assert db.get_index("Region") == ["ROW", "CHN"]
    assert db.Z.loc[rest, china] == original.loc["ROW_C24A", "CHN_C24A"] + 11
    assert db.Z.loc[china, rest] == original.loc["CHN_C24A", "ROW_C24A"] + 12
    assert db.Y.loc[rest, households] == original.loc["ROW_C24A", "ROW_HFCE"] + 13
    assert db.Y.loc[china, households] == original.loc["CHN_C24A", "ROW_HFCE"] + 14
    assert db.V.loc["VA", rest] == original.loc["VA", "ROW_C24A"] + 15
    assert db.E.iloc[0].tolist() == [1250, 0, 2.5, 4]
    metadata = db.info["oecd_icio"]["extensions"]["ghg"]
    assert metadata["region_alignment"] == "aggregate_row"
    assert metadata["row_aggregated_regions"] == ["A2_X"]

    with pytest.warns(UserWarning, match="OECD ICIO aggregated regions into ROW"):
        state = parse_oecd(source, model="ModelState", ghg_region_alignment="aggregate_row", **options)
    assert state.metadata.extra["oecd_icio"]["extensions"]["ghg"] == metadata
    ghg.iloc[1:].to_csv(csv_path, index=False)
    with pytest.raises(WrongInput, match="Missing GHGFP coordinates: 1"):
        parse_oecd(source, **options)


@pytest.mark.parametrize(("invalid", "error", "message"), [
    ("missing", WrongInput, "Missing GHGFP coordinates: 1"),
    ("duplicate", WrongFormat, "Repeated OECD GHGFP"),
    ("unit", WrongFormat, "observations, units or multipliers"),
    ("dataflow", WrongFormat, "Expected OECD GHGFP 2025"),
])
def test_oecd_icio_ghg_rejects_incompatible_data(oecd_ghg_pair, tmp_path, invalid, error, message):
    path, _, ghg = oecd_ghg_pair
    if invalid == "missing":
        ghg = ghg.iloc[:-1]
    elif invalid == "duplicate":
        ghg = pd.concat([ghg, ghg.iloc[:1]])
    elif invalid == "unit":
        ghg.loc[0, "UNIT_MEASURE"] = "K_CO2E"
    else:
        ghg["DATAFLOW"] = "an unrelated OECD series"
    csv_path = tmp_path / "scope.csv"
    ghg.to_csv(csv_path, index=False)
    with pytest.raises(error, match=message):
        parse_oecd(path, extensions="ghg", ghg_path=csv_path)


def test_build_oecd_sut_from_frames_returns_balanced_split_native_blocks():
    supply_frame, use_frame, useva_frame = _build_oecd_sut_frames()

    matrices, indexes, units, layout = build_oecd_sut_from_frames(
        supply_frame,
        use_frame,
        useva_frame,
        country="CZE",
        year=2022,
    )

    blocks = matrices["baseline"]
    assert layout.dataset_name == "OECD SUT CZE 2022"
    assert blocks["S"].shape == (3, 3)
    assert blocks["U"].shape == (3, 3)
    assert blocks["Yc"].shape == (3, 7)
    assert blocks["Va"].shape == (9, 3)
    assert blocks["Vc"].shape == (9, 3)
    assert indexes["a"]["main"] == ["A01", "B05", "O"]
    assert indexes["c"]["main"] == ["A01", "B05", "O"]
    assert indexes["n"]["main"] == ["HFCE", "NPISH", "GGFC", "GFCF", "INVNT", "VALUABLES", "EXPO"]
    assert "Compensation of employees" in indexes["f"]["main"]
    assert "Imports of goods and services" in indexes["f"]["main"]
    assert units["Activity"].loc["A01", "unit"] == "XCU"
    assert units["Commodity"].loc["O", "unit"] == "XCU"

    commodity_balance = (
        blocks["S"].sum(axis=0)
        + blocks["Vc"].sum(axis=0)
        - blocks["U"].sum(axis=1)
        - blocks["Yc"].sum(axis=1)
    ).abs().max()
    activity_balance = (
        blocks["U"].sum(axis=0)
        + blocks["Va"].sum(axis=0)
        - blocks["S"].sum(axis=1)
    ).abs().max()
    assert commodity_balance < 1e-9
    assert activity_balance < 1e-9


def test_oecd_sdmx_403_raises_actionable_wronginput():
    class ForbiddenResponse:
        status_code = 403
        text = "Forbidden"
        url = "https://sdmx.oecd.org/public/rest/data/example"

        def raise_for_status(self):
            raise requests.HTTPError("403 Client Error")

    class ForbiddenSession:
        def get(self, *args, **kwargs):
            return ForbiddenResponse()

    with pytest.raises(WrongInput, match="temporarily refused"):
        _read_sdmx_csv(
            "OECD.SDD.NAD,DSD_NASU@DF_SUPPLY_T1500,2.0",
            country="ITA",
            year=2022,
            session=ForbiddenSession(),
        )


def test_icio_paired_archive_and_projected_cp(tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    cp = pd.read_csv(_write_oecd_sample_csv(tmp_path, year=2023), index_col=0)
    cp.iloc[0, -1] += 17  # A published output can differ from the sum of sales.
    pyp = (cp * 2).rename(index={"OUT": "TOT"}, columns={"OUT": "TOTAL"})
    archive = tmp_path / "2021-2024.zip"
    with ZipFile(archive, "w") as bundle:
        for member, frame, name in [
            ("CP.zip", cp, "2023_PROJECTED.csv"), ("PYP.zip", pyp, "ICIO_PYP_2023.csv")
        ]:
            nested = BytesIO()
            with ZipFile(nested, "w") as inner:
                inner.writestr("data/" + name, frame.to_csv())
            bundle.writestr(member, nested.getvalue())
    with pytest.raises(WrongInput, match="Multiple ICIO"):
        parse_oecd(archive, year=2023)
    a = parse_oecd(archive, year=2023, price_basis="CP")
    b = parse_oecd(archive, year=2023, price_basis="pyp")
    for key in ["Z", "Y", "V", "X"]:
        pd.testing.assert_frame_equal(getattr(a, key) * 2, getattr(b, key))
    expected_output = a.Z.sum(axis=1) + a.Y.sum(axis=1)
    pd.testing.assert_series_equal(a.X.iloc[:, 0], expected_output, check_names=False)
    assert a.X.iloc[0, 0] == cp.iloc[0, -1] - 17
    assert a.z.iloc[0, 0] == pytest.approx(a.Z.iloc[0, 0] / expected_output.iloc[0])
    assert a.info["oecd_icio"]["price_basis"] == "CP"
    assert b.info["oecd_icio"]["price_basis"] == "PYP"
    a.parse_scenario("parse_oecd", path=archive, year=2023, price_basis="PYP", new_scenario="PYP")
    pd.testing.assert_frame_equal(a.query("X", scenarios="PYP"), b.X)
    assert "nominal" not in b.units["Sector"].iloc[0, 0]
    with pytest.raises(WrongInput, match="No matching"):
        parse_oecd(archive, year=2012)


def test_icio_historical_archive_preserves_regional_taxes(tmp_path):
    from zipfile import ZipFile

    frame = pd.read_csv(_write_oecd_sample_csv(tmp_path, year=2012), index_col=0)
    frame = frame.rename(index={"OUT": "OUTPUT", "VA": "VALU", "TLS": "AAA_TAXSUB"},
                         columns={"OUT": "TOTAL", "BBB_GFCF": "BBB_P33"})
    frame.loc["BBB_TAXSUB"] = -frame.loc["AAA_TAXSUB"]
    archive = tmp_path / "ICIO2018_2012.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("ICIO2018_2012.csv", frame.to_csv())
    db = parse_oecd(archive)
    assert db.meta.year == 2012 and "2018 edition" in db.meta.source
    assert list(db.V.index) == ["AAA_TAXSUB", "VALU", "BBB_TAXSUB"]
    assert db.V.loc["BBB_TAXSUB"].sum() == -10
    assert "P33" in db.Y.columns.get_level_values("Item")
    def item_first(label):
        country, sep, item = label.partition("_")
        return f"{item}_{country}" if sep else label
    transposed_codes = tmp_path / "ICIO2026_2012_SML.csv"
    frame.rename(index=item_first, columns=item_first).to_csv(transposed_codes)
    other = parse_oecd(transposed_codes)
    for block in ("Z", "Y", "V"):
        pd.testing.assert_frame_equal(getattr(db, block), getattr(other, block))


def test_icio_rdata_time_series(tmp_path):
    from shutil import which
    import subprocess
    from zipfile import ZipFile

    runtime = which("Rscript")
    if runtime is None:
        pytest.skip("base R is required to generate the OECD time-series fixture")
    subprocess.run([runtime, "--vanilla", "-e", """
        years <- c("2011","2012")
        sectors <- c("AAA_A01","BBB_A01")
        countries <- c("AAA","BBB")
        ICIO2025econZ <- array(1:8, c(2,2,2), dimnames=list(years,sectors,sectors))
        ICIO2025econHFCE <- array(1:8, c(2,2,2), dimnames=list(sectors,countries,years))
        ICIO2025econFD <- ICIO2025econHFCE + 1
        ICIO2025econVA <- matrix(c(1,2,4,6), 2, dimnames=list(years,sectors))
        ICIO2025econVAexTAX <- ICIO2025econVA - 1
        save(ICIO2025econZ, file="ICIO2025econZ.RData")
        save(ICIO2025econFD, ICIO2025econHFCE, ICIO2025econVA, ICIO2025econVAexTAX,
             file="ICIO2025econOTHER.RData")
    """], cwd=tmp_path, check=True)
    bundle = tmp_path / "bundles"
    bundle.mkdir()
    for source in tmp_path.glob("*.RData"):
        with ZipFile(bundle / source.with_suffix(".zip").name, "w") as archive:
            archive.write(source, source.name)
    db = parse_oecd(bundle, year=2012)
    assert db.meta.year == 2012
    assert db.Z.to_numpy().tolist() == [[2, 6], [4, 8]]
    assert db.V.to_numpy().tolist() == [[1, 1], [1, 5]]
    assert db.Y.xs("FD_RESIDUAL", level="Item", axis=1).sum().sum() == 4
    assert db.Y.sum().sum() == 30
    with pytest.raises(WrongInput, match="Specify year"):
        parse_oecd(bundle)
