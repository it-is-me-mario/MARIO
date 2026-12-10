from itertools import permutations, product

import numpy as np
import pandas as pd
import pytest

import mario
from mario.log_exc.exceptions import WrongInput


def _database(a, demand, intensity, *, regions=("ITA", "FRA"), unit="kt CO2e"):
    industries = pd.MultiIndex.from_product(
        [regions, ["Sector"], ["steel"]], names=["Region", "Level", "Item"]
    )
    final = pd.MultiIndex.from_product(
        [regions, ["Consumption category"], ["households", "capital"]],
        names=industries.names,
    )
    a = np.asarray(a, dtype=float)
    demand = np.asarray(demand, dtype=float)
    output = np.linalg.solve(np.eye(len(industries)) - a, demand.sum(axis=1))
    va = (1 - a.sum(axis=0)) * output
    units = {
        "Sector": pd.DataFrame({"unit": ["million USD"]}, index=["steel"]),
        "Factor of production": pd.DataFrame({"unit": "million USD"}, index=["labour", "capital"]),
        "Satellite account": pd.DataFrame({"unit": [unit]}, index=["GHG AR5 GWP-100"]),
    }
    return mario.Database(
        name="SDA fixture",
        table="IOT",
        Z=pd.DataFrame(a * output, index=industries, columns=industries),
        Y=pd.DataFrame(demand, index=industries, columns=final),
        V=pd.DataFrame([0.6 * va, 0.4 * va], index=units["Factor of production"].index, columns=industries),
        E=pd.DataFrame([intensity * output], index=units["Satellite account"].index, columns=industries),
        EY=pd.DataFrame(0.0, index=units["Satellite account"].index, columns=final),
        units=units,
        calc_all=False,
    )


@pytest.fixture
def endpoints():
    return [
        (
            np.array([[0.2, 0.1], [0.1, 0.3]]),
            np.array([[30, 20, 10, 25], [20, 5, 45, 15]]),
            np.array([1.0, 2.0]),
        ),
        (
            np.array([[0.4, 0.05], [0.1, 0.2]]),
            np.array([[35, 27, 19, 18], [6, 7, 48, 16]]),
            np.array([0.65, 2.1]),
        ),
        (
            np.array([[0.35, 0.12], [0.08, 0.27]]),
            np.array([[38, 31, 20, 21], [8, 9, 55, 26]]),
            np.array([0.55, 1.8]),
        ),
    ]


def test_sda_matches_all_states_and_the_average_of_six_orders(endpoints):
    base, target, current = [_database(*state) for state in endpoints]
    result = mario.sda(base, target, indicator="GHG AR5 GWP-100", current_price_target=current)

    def evaluate(f, a, y):
        requirements = np.linalg.solve(np.eye(2) - endpoints[a][0], endpoints[y][1])
        footprint = pd.DataFrame(
            endpoints[f][2][:, None] * requirements,
            index=["ITA", "FRA"],
            columns=pd.MultiIndex.from_product(
                [["ITA", "FRA"], ["Consumption category"], ["households", "capital"]],
                names=base.Y.columns.names,
            ),
        )
        return footprint.reindex(
            index=result.base.index.get_level_values("Region"), columns=result.base.columns,
        ).to_numpy()

    assert result.unit == "kt CO2e"
    assert result.base.columns.equals(base.Y.columns)
    assert result.base.index.equals(base.Z.index)
    assert len(result.states) == 8
    for bits in product(range(2), repeat=3):
        key = "".join(map(str, bits))
        np.testing.assert_allclose(result.states[key], evaluate(*bits))

    effects = np.zeros((3, *result.base.shape))
    for order in permutations(range(3)):
        bits = [0, 0, 0]
        for i in order:
            before = evaluate(*bits)
            bits[i] = 1
            effects[i] += evaluate(*bits) - before
    for name, expected in zip(("intensity", "technology", "final_demand"), effects / 6):
        np.testing.assert_allclose(result.contributions[name], expected)
    np.testing.assert_allclose(result.price_bridge, evaluate(2, 2, 2) - evaluate(1, 1, 1))
    np.testing.assert_allclose(sum(result.contributions.values()) + result.price_bridge, result.current_price_change)
    np.testing.assert_allclose(result.residual, 0, atol=1e-12)


@pytest.mark.parametrize("levels", [("Region",), ("Item",), ("Region", "Item")])
def test_sda_can_group_final_demand_without_changing_attribution(endpoints, levels):
    base, target, current = [_database(*state) for state in endpoints]
    options = dict(indicator="GHG AR5 GWP-100", current_price_target=current)
    detailed = mario.sda(base, target, **options)
    grouped = mario.sda(base, target, demand_group_by=levels, **options)
    for label, matrix in {**detailed.states, **detailed.contributions}.items():
        expected = matrix.T.groupby(level=list(levels), sort=False).sum().T
        actual = grouped.states[label] if label in grouped.states else grouped.contributions[label]
        pd.testing.assert_frame_equal(actual, expected, atol=1e-12)
    pd.testing.assert_frame_equal(
        grouped.price_bridge,
        detailed.price_bridge.T.groupby(level=list(levels), sort=False).sum().T,
        atol=1e-12,
    )


def test_sda_multiplier_matches_exploded_multipliers(endpoints):
    base, target, current = [_database(*state) for state in endpoints]
    result = mario.sda(
        base, target, indicator="GHG AR5 GWP-100", measure="multiplier", current_price_target=current,
    )
    assert result.factors == ("intensity", "technology")
    assert set(result.states) == {"00", "01", "10", "11"}
    assert result.unit == "kt CO2e / million USD"
    assert result.base.columns.equals(base.Z.columns)
    assert result.column_units.index.equals(result.base.columns)
    np.testing.assert_allclose(result.base, base.f_ex())
    np.testing.assert_allclose(result.target, target.f_ex())
    np.testing.assert_allclose(result.current_price_target, current.f_ex())
    np.testing.assert_allclose(sum(result.contributions.values()), result.real_change)

    factor = mario.sda(base, target, indicator="labour", measure="multiplier")
    np.testing.assert_allclose(factor.target, target.m_ex(factors="labour"))

    intensity = mario.sda(base, target, indicator=result.indicator, measure="multiplier", factors="intensity")
    pd.testing.assert_frame_equal(intensity.target, result.states["10"])
    pd.testing.assert_frame_equal(intensity.contributions["intensity"], intensity.real_change)


def test_sda_uses_selected_factor_order_and_fixed_endpoint(endpoints):
    base, target, current = [_database(*state) for state in endpoints]
    full = mario.sda(base, target, indicator="GDP")
    result = mario.sda(base, target, indicator="GDP", factors=("technology", "intensity"), fixed_at="target")
    assert result.factors == ("technology", "intensity")
    assert result.fixed_at == "target"
    pd.testing.assert_frame_equal(result.base, full.states["001"])
    pd.testing.assert_frame_equal(result.states["10"], full.states["011"])
    pd.testing.assert_frame_equal(result.target, full.states["111"])
    np.testing.assert_allclose(sum(result.contributions.values()), result.real_change)
    with pytest.raises(WrongInput, match="price bridge requires all factors"):
        mario.sda(base, target, indicator="GDP", factors="technology", current_price_target=current)
    with pytest.raises(WrongInput, match="must be selected from"):
        mario.sda(base, target, indicator="GDP", measure="multiplier", factors="final_demand")
    with pytest.raises(WrongInput, match="Unavailable levels"):
        mario.sda(base, target, indicator="GDP", demand_group_by="Country")


def test_sda_aligns_reordered_states_and_supports_exact_factor_and_gdp(endpoints):
    base = _database(*endpoints[0])
    a, demand, intensity = endpoints[1]
    normal = _database(a, demand, intensity)
    reversed_order = normal.copy()
    industries = reversed_order.Z.index[::-1]
    reversed_order.set_block("Z", reversed_order.Z.loc[industries, industries])
    reversed_order.set_block("Y", reversed_order.Y.loc[industries, reversed_order.Y.columns[::-1]])
    reversed_order.set_block("E", reversed_order.E.loc[:, industries])
    reversed_order.set_block("V", reversed_order.V.loc[:, industries])
    assert reversed_order.query("z").index.equals(industries)
    for indicator in ("labour", "GDP", "GHG AR5 GWP-100"):
        result = mario.sda(base, reversed_order, indicator=indicator)
        expected = mario.sda(base, normal, indicator=indicator)
        pd.testing.assert_frame_equal(result.target, expected.target)
        assert result.price_bridge is None
        assert result.current_price_change is None
    result = mario.sda(base, normal, indicator="GDP")
    np.testing.assert_allclose(result.base.sum(axis=1), base.GDP(total=False)["GDP"])
    np.testing.assert_allclose(result.target.sum(axis=1), normal.GDP(total=False)["GDP"])
    with pytest.raises(WrongInput, match="must exactly match"):
        mario.sda(base, normal, indicator="ghg")
    with pytest.raises(WrongInput, match="same indicator and production units"):
        mario.sda(base, _database(*endpoints[1], unit="kg CO2e"), indicator="GHG AR5 GWP-100")


def test_sda_rejects_nonzero_flow_at_zero_output():
    idle = _database([[0.1, 0], [0, 0]], [[6, 1, 1, 0], [0, 0, 0, 0]], [1, 0])
    result = mario.sda(idle, idle, indicator="GHG AR5 GWP-100")
    assert (result.target.loc["FRA"] == 0).all().all()
    bad = idle.E.copy()
    bad.loc["GHG AR5 GWP-100", ("FRA", "Sector", "steel")] = 1
    idle.set_block("E", bad)
    with pytest.raises(WrongInput, match="zero-output industries.*FRA"):
        mario.sda(idle, idle, indicator="GHG AR5 GWP-100")
