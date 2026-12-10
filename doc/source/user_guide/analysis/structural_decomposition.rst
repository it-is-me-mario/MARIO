:page-type: Guide
:summary: Attribute changes in IOT footprints and multipliers to selected factors.

Structural decomposition analysis
=================================

Use :func:`mario.sda` to compare two IOTs or two scenarios with compatible
industry labels and units. Select one exact satellite
or factor-of-production account label.

Compare consecutive years
-------------------------

Download the paired 2011–2015 OECD ICIO archive. The
:doc:`OECD guide </notebooks/parsers/oecd/walkthrough_oecd>` covers local
archives, the optional Scope 1 account and how to provide a saved emissions CSV.
Pair CP 2011 with PYP 2012 to measure change at 2011 prices. Supply CP 2012
as the optional target for the price bridge.

.. code-block:: python

   import mario

   archive = "/path/to/2011-2015.zip"
   base = mario.parse_oecd(archive, year=2011, price_basis="CP", extensions="ghg")
   target = mario.parse_oecd(archive, year=2012, price_basis="PYP", extensions="ghg")
   current = mario.parse_oecd(archive, year=2012, price_basis="CP", extensions="ghg")

   result = mario.sda(
       base=base,
       target=target,
       indicator="GHG AR5 GWP-100",
       current_price_target=current,
   )

The result contains footprints in kt CO2e by producing industry and the
original final-demand columns of ``Y``. Use
``result.contributions["intensity"]``, ``["technology"]`` and
``["final_demand"]`` to inspect each effect. Their sum reconstructs
``result.real_change``. Adding ``result.price_bridge`` recovers
``result.current_price_change``. To report emissions by country of origin,
sum the industry axis by ``Region``.

Choose the final-demand detail
------------------------------

When final demand varies, the two states must share its column labels. Pass
``demand_group_by="Region"`` to sum demand categories within each destination
before the calculation. This is the choice used in the Rocchi example.
To pool the same categories across regions, use ``demand_group_by="Item"``.
You can keep multiple named levels, for example ``("Region", "Item")``.
With the same grouping across states, aggregating the results gives the
same signals as grouping demand before the calculation.

Choose the indicator
--------------------

The exact label can select a satellite row in ``E`` or a factor row in
``V``. Use ``indicator="GDP"`` to attribute the industry total used by
:doc:`Database.GDP </api_document/mario.CoreModel.GDP>`. The total follows
the valuation and coverage of ``V``. The footprint covers industry accounts
induced by final demand. Direct final-demand accounts in ``EY`` or ``VY``
are outside that boundary.

Choose a measure and factors
----------------------------

Use ``measure="multiplier"`` to decompose the footprint per unit of demand
for an industry. The multiplier's rows identify contributing industries and
its columns identify delivering industries. For one environmental account
the endpoint matches :meth:`mario.CoreModel.f_ex`, and for one production
factor it matches :meth:`mario.CoreModel.m_ex`. By default the multiplier
decomposition varies intensity and production structure.

.. code-block:: python

   multiplier = mario.sda(
       base, target, indicator="GHG AR5 GWP-100", measure="multiplier"
   )

Pass ``factors`` to select which terms vary. For a footprint contrast at
target demand, vary intensity and technology and take the omitted demand
from the target.

.. code-block:: python

   at_target_demand = mario.sda(
       base, target, indicator="GHG AR5 GWP-100",
       factors=("intensity", "technology"), fixed_at="target",
   )

The optional price bridge requires all the factors of the selected measure.
It compares the complete target case at both price bases.

Interpret the mixed states
--------------------------

The state keys follow ``result.factors``. For the default footprint, they
select intensity, technical coefficients and final demand in that order.
In ``result.states["011"]``, the technology and demand come from the target
and the intensity comes from the base. MARIO evaluates the combinations of
the selected factors and averages the effects across their substitution orders.
It uses the selected scenarios' production vectors as intensity denominators.
Match production, classifications and valuation when comparing with an
independent SDA.
