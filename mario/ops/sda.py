"""Exact structural decomposition of aligned IOT footprints and multipliers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product
from math import comb

import numpy as np
import pandas as pd

from mario.api.database import Database
from mario.compute.helpers import dense_values
from mario.compute.linear_solvers import solve_sparse_system
from mario.compute.runtime import effective_compute_options
from mario.log_exc.exceptions import WrongInput

_FOOTPRINT_FACTORS = ("intensity", "technology", "final_demand")
_MEASURE_FACTORS = {"footprint": _FOOTPRINT_FACTORS, "multiplier": _FOOTPRINT_FACTORS[:2]}


@dataclass(frozen=True)
class SDAResult:
    """Mixed states and contributions by producing industry.

    Attributes
    ----------
    indicator : str
        Selected account label.
    unit : str
        Indicator unit for footprints or unit per unit of column output for
        multipliers.
    measure : {"footprint", "multiplier"}
        Quantity represented by every state and contribution.
    factors : tuple of str
        Ordered factors that vary between the two states.
    fixed_at : {"base", "target"}
        Source of the omitted factors.
    states : dict of str to pandas.DataFrame
        Mixed states with one binary digit per factor. Rows are producing
        industries. Columns describe final demand for footprints and the
        delivering industry for multipliers.
    contributions : dict of str to pandas.DataFrame
        Shapley contribution of each selected factor, with the same axes as
        the mixed states.
    current_price_target : pandas.DataFrame or None
        Measure evaluated on the target current-price table, when supplied.
    column_units : pandas.Series or None
        Denominator output unit of each industry column in multiplier mode.
    """

    indicator: str
    unit: str
    states: dict[str, pd.DataFrame]
    contributions: dict[str, pd.DataFrame]
    current_price_target: pd.DataFrame | None = None
    measure: str = "footprint"
    factors: tuple[str, ...] = _FOOTPRINT_FACTORS
    fixed_at: str = "base"
    column_units: pd.Series | None = None

    @property
    def base(self) -> pd.DataFrame:
        """State with all selected factors at their base values."""
        return self.states["0" * len(self.factors)]

    @property
    def target(self) -> pd.DataFrame:
        """State with all selected factors at their target values."""
        return self.states["1" * len(self.factors)]

    @property
    def real_change(self) -> pd.DataFrame:
        """Target state minus base state at comparable prices."""
        return self.target - self.base

    @property
    def price_bridge(self) -> pd.DataFrame | None:
        """Current-price target minus the comparable-price target, if supplied."""
        if self.current_price_target is None:
            return None
        return self.current_price_target - self.target

    @property
    def current_price_change(self) -> pd.DataFrame | None:
        """Current-price target minus base footprint, if supplied."""
        if self.current_price_target is None:
            return None
        return self.current_price_target - self.base

    @property
    def residual(self) -> pd.DataFrame:
        """Difference between the endpoint change and its decomposition."""
        return self.real_change - sum(self.contributions.values())


@dataclass(frozen=True)
class _IOTState:
    coefficients: pd.DataFrame
    demand: pd.DataFrame | None
    intensity: pd.Series
    unit: str
    sector_units: pd.Series


def _require_same_labels(axis, expected, description):
    if not axis.is_unique or not expected.is_unique:
        raise WrongInput(f"SDA requires unique labels on the {description} axis.")
    if len(axis) != len(expected) or not axis.isin(expected).all():
        raise WrongInput(f"SDA requires matching labels on the {description} axis.")


def _read_state(db, scenario, indicator, *, read_demand, demand_group_by, reference=None):
    if not isinstance(db, Database) or db.table_type != "IOT":
        raise WrongInput("SDA requires MARIO IOT Database objects.")

    satellite_units = db.units["Satellite account"]["unit"]
    factor_units = db.units["Factor of production"]["unit"]
    if indicator == "GDP":
        block_name = "V"
        selected_units = factor_units
    else:
        is_satellite = indicator in satellite_units.index
        is_factor = indicator in factor_units.index
        if is_satellite and is_factor:
            raise WrongInput(f"SDA indicator {indicator!r} matches both a satellite and a factor account.")
        if not (is_satellite or is_factor):
            raise WrongInput(f"SDA indicator {indicator!r} must exactly match an account label or 'GDP'.")
        block_name = "E" if is_satellite else "V"
        selected_units = (satellite_units if is_satellite else factor_units).loc[[indicator]]
    if not selected_units.index.is_unique:
        raise WrongInput(f"SDA indicator {indicator!r} requires unique account labels.")
    if selected_units.empty or selected_units.isna().any() or selected_units.nunique() != 1:
        raise WrongInput(f"SDA indicator {indicator!r} requires one known unit.")
    unit = selected_units.iloc[0]

    names = ["z", "X", block_name]
    if read_demand:
        names.append("Y")
    blocks = db.query(names, scenarios=scenario)
    coefficients = blocks["z"]
    industries = coefficients.index if reference is None else reference.coefficients.index
    for axis, description in (
        (coefficients.index, "coefficient row"),
        (coefficients.columns, "coefficient column"),
        (blocks["X"].index, "output"),
        (blocks[block_name].columns, "indicator"),
    ):
        _require_same_labels(axis, industries, description)
    if not (coefficients.index.equals(industries) and coefficients.columns.equals(industries)):
        coefficients = coefficients.reindex(index=industries, columns=industries)

    sector_units = db.units["Sector"]["unit"].reindex(industries.get_level_values("Item"))
    if sector_units.isna().any():
        raise WrongInput("SDA requires known production units.")
    if reference is not None and (
        unit != reference.unit
        or not np.array_equal(sector_units.to_numpy(), reference.sector_units.to_numpy())
    ):
        raise WrongInput("SDA requires the same indicator and production units across states.")

    flows = blocks[block_name].reindex(columns=industries)
    if indicator == "GDP":
        amounts = dense_values(flows).sum(axis=0)
    else:
        amounts = dense_values(flows.loc[indicator])
    output = dense_values(blocks["X"].reindex(industries)).ravel()
    if not (np.isfinite(amounts).all() and np.isfinite(output).all()):
        raise WrongInput("SDA requires finite indicator flows and production.")
    invalid = (output == 0) & (amounts != 0)
    if invalid.any():
        raise WrongInput(f"SDA found nonzero {indicator!r} on zero-output industries: {industries[invalid][:5].tolist()!r}.")
    intensity = pd.Series(
        np.divide(amounts, output, out=np.zeros_like(amounts), where=output != 0),
        index=industries,
    )

    demand = None
    if read_demand:
        demand = blocks["Y"]
        _require_same_labels(demand.index, industries, "final-demand row")
        if not demand.columns.is_unique:
            raise WrongInput("SDA requires unique final-demand column labels.")
        demand = demand.reindex(index=industries)
        demand = pd.DataFrame(dense_values(demand), index=industries, columns=demand.columns)
        if not np.isfinite(demand.to_numpy()).all():
            raise WrongInput("SDA requires finite final demand.")
        if demand_group_by is not None:
            missing = [level for level in demand_group_by if demand.columns.names.count(level) != 1]
            if missing:
                raise WrongInput(f"SDA requires unique final-demand levels. Unavailable levels: {missing}.")
            demand = demand.T.groupby(level=list(demand_group_by), sort=False).sum().T
        if reference is not None and reference.demand is not None:
            _require_same_labels(demand.columns, reference.demand.columns, "final-demand column")
            demand = demand.reindex(columns=reference.demand.columns)
    return _IOTState(coefficients, demand, intensity, unit, sector_units)


def _shapley_contributions(states, factors):
    contributions = {}
    count = len(factors)
    for position, factor in enumerate(factors):
        effect = states["0" * count] * 0.0
        for key, without in states.items():
            if key[position] == "0":
                with_factor = key[:position] + "1" + key[position + 1:]
                weight = 1 / (count * comb(count - 1, key.count("1")))
                effect += weight * (states[with_factor] - without)
        contributions[factor] = effect
    return contributions


def _normalize_labels(labels, parameter):
    if isinstance(labels, str):
        labels = (labels,)
    if not isinstance(labels, Sequence) or not labels or any(
        not isinstance(label, str) or not label for label in labels
    ):
        raise WrongInput(f"SDA {parameter} requires one or more nonempty labels.")
    if len(set(labels)) != len(labels):
        raise WrongInput(f"SDA {parameter} requires distinct labels.")
    return tuple(labels)


def _solve_demands(endpoints, demands, factors, fixed_bit, solver):
    technologies = (0, 1) if "technology" in factors else (fixed_bit,)
    rhs = pd.concat(demands, axis=1) if len(demands) > 1 else next(iter(demands.values()))
    production = {}
    for technology in technologies:
        solved = solve_sparse_system(endpoints[technology].coefficients, rhs, solver=solver)
        for demand in demands:
            production[technology, demand] = solved[demand] if len(demands) > 1 else solved
    return production


def sda(
    base: Database,
    target: Database,
    *,
    indicator: str,
    measure: str = "footprint",
    factors: str | Sequence[str] | None = None,
    fixed_at: str = "base",
    demand_group_by: str | Sequence[str] | None = None,
    base_scenario: str = "baseline",
    target_scenario: str = "baseline",
    current_price_target: Database | None = None,
    current_price_scenario: str = "baseline",
) -> SDAResult:
    r"""Decompose the change in an IOT footprint or multiplier using exact Shapley.

    An IOT footprint combines a direct indicator intensity, technical
    coefficients and final demand. Its formula is

    .. math::

       F = \operatorname{diag}(f) (I-A)^{-1} Y.

    A multiplier uses :math:`\operatorname{diag}(f)(I-A)^{-1}`.
    Rows are producing industries. Columns retain final-demand labels for
    footprints and industry labels for multipliers.

    Parameters
    ----------
    base, target : Database
        IOT states with matching industry labels and compatible units. If
        final demand varies, its columns must match after optional grouping.
        Provide comparable prices for a real change across years.
    indicator : str
        Exact label of a row in ``E`` or ``V``. The reserved value ``"GDP"``
        sums the industry accounts in ``V``, as in ``Database.GDP()``.
        The result uses those accounts' valuation and industry coverage.
    measure : {"footprint", "multiplier"}, optional
        Quantity to decompose. Defaults to ``"footprint"``.
    factors : str or sequence of str, optional
        Select factors in the desired state-key order. For footprints the
        available factors are ``"intensity"``, ``"technology"`` and
        ``"final_demand"``. Multipliers use the first two. By default all
        factors of the selected measure vary in the order listed here.
    fixed_at : {"base", "target"}, optional
        State supplying all omitted factors. Defaults to ``"base"``.
    demand_group_by : str or sequence of str, optional
        Final-demand column levels to keep in footprint mode. By default the
        original columns of ``Y`` are preserved. For example, ``"Region"``
        sums demand categories within each destination region.
    base_scenario, target_scenario : str, optional
        Scenarios in ``base`` and ``target``. Defaults to ``"baseline"``.
    current_price_target : Database, optional
        Current-price table for the same observation year as ``target``.
        The bridge equals its measure minus the measure of the comparable-price
        target. Supply it when all factors of the chosen measure vary.
    current_price_scenario : str, optional
        Scenario in ``current_price_target``. Defaults to ``"baseline"``.

    Returns
    -------
    SDAResult
        Mixed states keyed by one digit per selected factor in ``result.factors``
        order. A digit of 0 selects the base and 1 selects the target.
        The ``contributions`` sum to ``real_change`` within rounding precision.
        The optional ``price_bridge`` reconciles that change with
        ``current_price_change``.

    Notes
    -----
    A zero-output industry with a zero indicator flow has zero intensity.
    A nonzero flow at zero output is rejected. The footprint attributes
    industry accounts induced by final demand. Direct household accounts in
    ``EY`` and final-use tax accounts in ``VY`` are outside this calculation.
    """
    if not isinstance(indicator, str) or not indicator:
        raise WrongInput("SDA requires a nonempty indicator label.")
    if not isinstance(measure, str) or measure not in _MEASURE_FACTORS:
        raise WrongInput("SDA measure must be 'footprint' or 'multiplier'.")
    available = _MEASURE_FACTORS[measure]
    factors = available if factors is None else _normalize_labels(factors, "factors")
    if any(factor not in available for factor in factors):
        raise WrongInput(f"SDA factors for {measure!r} must be selected from {available}.")
    if not isinstance(fixed_at, str) or fixed_at not in ("base", "target"):
        raise WrongInput("SDA fixed_at must be 'base' or 'target'.")
    if current_price_target is not None and set(factors) != set(available):
        raise WrongInput("The SDA price bridge requires all factors of the chosen measure.")
    if demand_group_by is not None:
        if measure == "multiplier":
            raise WrongInput("SDA demand_group_by applies to footprints.")
        demand_group_by = _normalize_labels(demand_group_by, "demand_group_by")

    vary_demand = "final_demand" in factors
    start = _read_state(
        base, base_scenario, indicator, demand_group_by=demand_group_by,
        read_demand=measure == "footprint" and (vary_demand or fixed_at == "base"),
    )
    end = _read_state(
        target, target_scenario, indicator, demand_group_by=demand_group_by, reference=start,
        read_demand=measure == "footprint" and (vary_demand or fixed_at == "target"),
    )
    fixed_bit = int(fixed_at == "target")
    endpoints = (start, end)
    if measure == "footprint":
        demand_bits = (0, 1) if vary_demand else (fixed_bit,)
        demands = {bit: endpoints[bit].demand for bit in demand_bits}
        unit = start.unit
        column_units = None
    else:
        industries = start.coefficients.index
        identity = pd.DataFrame(np.eye(len(industries)), index=industries, columns=industries)
        demands = {fixed_bit: identity}
        column_units = start.sector_units.set_axis(industries)
        denominator = column_units.iloc[0] if column_units.nunique() == 1 else "column unit"
        unit = f"{start.unit} / {denominator}"

    solver = "umfpack" if effective_compute_options().linear_solver == "umfpack" else "scipy"
    production = _solve_demands(endpoints, demands, factors, fixed_bit, solver)
    states = {}
    for bits in product((0, 1), repeat=len(factors)):
        selection = dict.fromkeys(_FOOTPRINT_FACTORS, fixed_bit)
        selection.update(zip(factors, bits))
        key = "".join(map(str, bits))
        requirements = production[selection["technology"], selection["final_demand"]]
        states[key] = requirements.mul(endpoints[selection["intensity"]].intensity, axis="index")

    current_measure = None
    if current_price_target is not None:
        current = _read_state(
            current_price_target, current_price_scenario, indicator, reference=start,
            demand_group_by=demand_group_by, read_demand=measure == "footprint",
        )
        rhs = current.demand if measure == "footprint" else identity
        requirements = solve_sparse_system(current.coefficients, rhs, solver=solver)
        current_measure = requirements.mul(current.intensity, axis="index")
    return SDAResult(
        indicator=indicator, unit=unit, states=states,
        contributions=_shapley_contributions(states, factors),
        current_price_target=current_measure, measure=measure,
        factors=factors, fixed_at=fixed_at, column_units=column_units,
    )
