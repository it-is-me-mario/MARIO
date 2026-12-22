"""Hybrid regional workflows retain import quantities and their product units."""

import numpy as np
import pandas as pd
import pytest

import mario
from mario.log_exc.exceptions import NotImplementable
from tests.api.test_regional_indexes import regional_database


@pytest.fixture(params=[False, True], ids=["dense", "sparse"])
def hybrid_sut(request):
    db = regional_database(
        {r: ["Industry", "Power"] for r in ("IT", "DE")},
        {r: ["Goods", "Electricity"] for r in ("IT", "DE")},
    )
    db.units["Activity"].loc[:, "unit"] = "EUR"
    db.units["Commodity"].loc[:, "unit"] = ["tonnes", "TJ"]
    values = {
        "S": [[80, 10, 0, 0], [20, 90, 0, 0], [0, 0, 40, 5], [0, 0, 10, 95]],
        "U": [[5, 4, 3, 7], [2, 8, 1, 6], [9, 4, 5, 8], [6, 2, 7, 9]],
        "Yc": [[60, 21], [70, 13], [11, 13], [9, 67]],
        "Va": [[10, 20, 30, 40]], "Ea": [[1, 2, 3, 4]], "EY": [[5, 6]],
    }
    for name in ("S", "U", "Ya", "Yc", "Va", "Vc", "Ea", "Ec", "VY", "EY"):
        frame = db.query(name)
        frame = pd.DataFrame(values.get(name, 0.0), index=frame.index, columns=frame.columns, dtype=float)
        if request.param:
            frame = frame.astype(pd.SparseDtype(float, 0.0))
        db.set_block(name, frame)
    return db


def dense(frame):
    return frame.sparse.to_dense() if all(isinstance(d, pd.SparseDtype) for d in frame.dtypes) else frame


@pytest.mark.parametrize("representation", ["factor-accounts", "separate"])
@pytest.mark.parametrize("resolution", ["aggregate", "by_region"])
def test_hybrid_national_uses_reconcile_per_product_and_buyer(hybrid_sut, representation, resolution):
    source = hybrid_sut
    local = source.to_single_region("IT", imports_by="commodity", trade_resolution=resolution,
                                    import_representation=representation, inplace=False)
    native = local.to_import_representation("separate", inplace=False)
    assert source.regions == ["IT", "DE"]
    assert native.is_hybrid
    for name in ("S", "Va", "Ea", "Ec"):
        original = dense(source.query(name))
        expected = original.loc[:, original.columns.get_level_values(0) == "IT"]
        if name == "S":
            expected = expected.loc[expected.index.get_level_values(0) == "IT"]
        actual = dense(native.query(name))
        if name == "Va" and resolution == "by_region":
            actual = actual.set_axis(actual.index.get_level_values(-1).rename("Item"))
        pd.testing.assert_frame_equal(actual, expected)
    for product in source.commodities:
        for name, imported in (("U", "IMP_a"), ("Yc", "IMP_Y")):
            original = dense(source.query(name))
            buyers = original.columns[original.columns.get_level_values(0) == "IT"]
            total = original.xs(product, level="Item").loc[:, buyers].sum(axis=0)
            domestic = dense(native.query(name)).xs(product, level="Item").loc[:, buyers].sum(axis=0)
            imports = dense(native.query(imported))
            imported_total = imports.loc[imports.index.get_level_values("Commodity") == product, buyers].sum(axis=0)
            np.testing.assert_allclose(domestic + imported_total, total)
    np.testing.assert_allclose(dense(native.IMP_a).to_numpy(), [[9, 4], [6, 2]])
    np.testing.assert_allclose(dense(native.IMP_Y).iloc[:, 0], [11, 9])
    np.testing.assert_allclose(dense(native.IMP_c), 0)
    restored = native.to_import_representation("factor-accounts", inplace=False)
    combined = local.to_import_representation("factor-accounts", inplace=False)
    for name in ("Va", "Vc", "VY"):
        pd.testing.assert_frame_equal(dense(restored.query(name)), dense(combined.query(name)))


@pytest.mark.parametrize("representation", ["factor-accounts", "separate"])
@pytest.mark.parametrize("file_format,flat", [("excel", False), ("parquet", False), ("parquet", True)])
def test_hybrid_units_and_imports_survive_round_trip(tmp_path, hybrid_sut, representation, file_format, flat):
    db = hybrid_sut.to_single_region("IT", imports_by="commodity", trade_resolution="by_region",
                                    import_representation=representation, inplace=False)
    if file_format == "excel":
        path = tmp_path / "hybrid.xlsx"
        db.to_excel(path=path, flows=True, coefficients=False)
        loaded = mario.parse_from_excel(str(path), table="SUT", mode="flows", data_sheet="flows", calc_all=False)
    else:
        db.to_parquet(path=tmp_path, flows=True, coefficients=False, flat=flat)
        loaded = mario.parse_from_parquet(str(tmp_path), table="SUT", mode="flows", flat=flat, calc_all=False)
    assert loaded.is_hybrid
    assert loaded.configuration == db.configuration
    for product, unit in (("Goods", "tonnes"), ("Electricity", "TJ")):
        assert loaded.units["Commodity"].loc[product, "unit"] == unit
    for name in ("U", "Yc", "Va", "Vc", "VY"):
        expected = dense(db.query(name))
        actual = dense(loaded.query(name)).reindex(index=expected.index, columns=expected.columns)
        pd.testing.assert_frame_equal(actual, expected, check_dtype=False)
    native = loaded.to_import_representation("separate", inplace=False)
    assert native.IMP_a.index.names == ["Region", "Commodity"]
    native.export(["IMP_a", "IMP_Y", "imp_a"], path=tmp_path / "flat")
    exported = pd.read_csv(next((tmp_path / "flat").rglob("*.csv")))
    for product, unit in (("Goods", "tonnes"), ("Electricity", "TJ")):
        rows = exported[exported["Commodity_from"] == product]
        assert set(rows.loc[rows["Matrix"] == "IMP_a", "Unit"]) == {unit}
        assert set(rows.loc[rows["Matrix"] == "IMP_Y", "Unit"]) == {unit}
        assert set(rows.loc[rows["Matrix"] == "imp_a", "Unit"]) == {unit + "/EUR"}
    combined = loaded.to_import_representation("factor-accounts", inplace=False)
    combined.export(["Va", "VY"], path=tmp_path / "combined")
    factors = pd.read_csv(next((tmp_path / "combined").rglob("*.csv")))
    imported = factors[factors["Factor of production_from"] == "imports"]
    for product, unit in (("Goods", "tonnes"), ("Electricity", "TJ")):
        assert set(imported.loc[imported["Commodity_from"] == product, "Unit"]) == {unit}


@pytest.mark.parametrize("by", [None, "activity"])
def test_hybrid_extraction_rejects_mixed_unit_import_totals(hybrid_sut, by):
    with pytest.raises(NotImplementable, match="imports_by='commodity'"):
        hybrid_sut.to_single_region("IT", imports_by=by)
    assert hybrid_sut.regions == ["IT", "DE"]


@pytest.mark.parametrize("block,cell", [("S", (0, 2)), ("Ya", (2, 0))])
def test_hybrid_unsupported_activity_trade_leaves_source_unchanged(hybrid_sut, block, cell):
    frame = dense(hybrid_sut.query(block)).copy()
    frame.iloc[cell] = 1
    hybrid_sut.set_block(block, frame)
    with pytest.raises(NotImplementable, match="Hybrid extraction cannot"):
        hybrid_sut.to_single_region("IT", imports_by="commodity")
    assert hybrid_sut.regions == ["IT", "DE"]
    pd.testing.assert_frame_equal(dense(hybrid_sut.query(block)), frame)


def test_hybrid_supply_imports_retain_receiving_commodity_units(hybrid_sut):
    frame = dense(hybrid_sut.S).copy()
    frame.iloc[2, 0] = 2.5
    hybrid_sut.set_block("S", frame)
    regional = hybrid_sut.to_single_region("IT", imports_by="commodity",
                                           import_representation="separate", inplace=False)
    np.testing.assert_allclose(dense(regional.IMP_c).to_numpy(), [[2.5, 0], [0, 0]])


def test_hybrid_import_units_follow_commodity_aggregation(tmp_path, hybrid_sut):
    regional = hybrid_sut.to_single_region("IT", imports_by="commodity",
                                           import_representation="separate", inplace=False)
    regional.aggregate(
        {"Commodity": pd.DataFrame({"Aggregation": ["Materials", "Power"]}, index=["Goods", "Electricity"])},
        levels=["Commodity"], calc_all=False, zero_output_epsilon=None,
    )
    regional.export("IMP_a", path=tmp_path)
    exported = pd.read_csv(next(tmp_path.rglob("*.csv")))
    assert set(exported.loc[exported["Commodity_from"] == "Materials", "Unit"]) == {"tonnes"}
    assert set(exported.loc[exported["Commodity_from"] == "Power", "Unit"]) == {"TJ"}
    assert exported["Value"].sum() == pytest.approx(21)
