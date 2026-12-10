:page-type: Database guide
:summary: Import OECD ICIO, national IOT or supply-use data and optionally attach ICIO Scope 1 emissions.

OECD
====

.. container:: mario-companion

   :download:`Download notebook <walkthrough_oecd.ipynb>`

The dataset selector identifies different source families. National IOT and SUT workflows use different inputs and country/year options.

Import
------

.. container:: mario-recipe

   .. code-block:: python

      import mario

      db = mario.parse_oecd(path="/path/to/2022_SML.csv", dataset="ICIO")

   .. container:: mario-result

      **Result** · A MARIO database. Inspect ``db``, ``db.get_index("all")``
      and ``db.units`` before selecting quantities for your analysis.

Inputs and options
------------------

.. mario-details:: Relevant source pages

   - OECD ICIO page: `Inter-country input-output tables <https://www.oecd.org/en/data/datasets/inter-country-input-output-tables.html>`__
   - ICIO paired tables: `Current and previous-year prices <https://www.oecd.org/en/data/datasets/global-value-chain-data-across-trade-multinationals-and-services.html#pyp-icio>`__
   - OECD national IOT page: `Input-output tables <https://www.oecd.org/en/data/datasets/input-output-tables.html>`__
   - OECD SUT page: `Supply and use tables <https://www.oecd.org/en/data/datasets/supply-and-use-tables.html>`__

   Supply local economic tables for ``ICIO`` and national ``IOT``. MARIO
   can fetch optional ICIO emissions and national ``SUT`` data from the OECD
   SDMX API.

.. mario-details:: Key arguments

   The key public arguments are:

   - ``path``: one local OECD file or one directory containing multiple OECD files;
   - ``dataset``: choose ``"ICIO"``, ``"IOT"``, or ``"SUT"``;
   - ``year``: used to disambiguate directories and required for ``dataset="SUT"``;
   - ``country``: used to disambiguate national IOT files and required for ``dataset="SUT"``.

.. mario-details:: Direct file path vs directory path

   Use a **direct file path** when you already know the exact OECD file to parse. This is the simplest workflow and usually means you do not need any further disambiguation.

   Use a **directory path** when you keep several OECD files together. In that case MARIO scans the directory and then uses ``dataset=``, ``year=``, and sometimes ``country=`` to pick the correct candidate.

.. mario-details:: Expected local layouts and caveats

   Typical local layouts are:

   For ``dataset="ICIO"``:

   .. code:: text

      OECD/ICIO/
      ├── Extended/
      │   └── 2022.csv
      └── Regular/
          └── 2022_SML.csv

   For ``dataset="IOT"``:

   .. code:: text

      OECD/IOT/TTL/
      └── ITA2022ttl.csv

   For ``dataset="SUT"``, ``path`` is not required; use ``country=`` and ``year=`` to select the SDMX slice.

   Practical caveats:

   - the ``IOT`` workflow supports only the OECD accounts labeled as total table;
   - in the extended ``ICIO`` release, ``CN1`` and ``CN2`` are aggregated automatically into ``CHN``, and ``MX1`` and ``MX2`` into ``MEX``.

   .. code:: python

      import mario

.. mario-details:: Parse one explicit OECD ICIO csv

   Choose **Regular** (``2022_SML.csv``) or **Extended** (``2022.csv``) and pass the exact local file. Both editions have been parsed and checked for every year from **1995 to 2022** in the Database explorer.

   Extended separates parts of Chinese and Mexican production in its original files. MARIO sums ``CN1``/``CN2`` into ``CHN`` and ``MX1``/``MX2`` into ``MEX``, so both editions expose the same national regions and industry classification after parsing. The downloadable set lists describe these parsed sets.

   The 2026 Regular and Extended annual files include additional regional
   groups. MARIO preserves compound names such as ``A2_X`` and ``E_O`` on the
   industry and final-demand axes. For example, ``A2_X_HFCE`` identifies
   household final consumption in ``A2_X``.

   For a directory containing several years, point ``path`` to the specific ``Regular`` or ``Extended`` folder and also pass ``year=2022``. Use ``calc_all=False`` when you only need the original matrices and sets.

   The browser sums the ``VA`` row for value added. GDP also includes
   ``TLS`` on intermediate and final uses. Read final-use taxes from the
   original CSV because MARIO’s ``V`` contains industry columns only. These
   ICIO files contain economic accounts in nominal million USD.

   .. code:: python

      db = mario.parse_oecd(
          path="/path/to/2022_SML.csv",
          dataset="ICIO",
      )

      db

.. mario-details:: Select a table from a CP/PYP block

   Download one multi-year block from the OECD paired tables. Pass the original
   ZIP and select the year and price basis. MARIO reads the published values
   and keeps each final-demand category by destination. Both bases use million
   USD. Inspect ``db.info["oecd_icio"]["price_basis"]`` for the basis of the
   source file.

   .. code-block:: python

      block = "/path/to/2021-2024.zip"
      cp = mario.parse_oecd(block, year=2021, price_basis="CP")
      pyp = mario.parse_oecd(block, year=2022, price_basis="PYP")

   These two tables are both valued at 2021 prices. For 2022 at its own
   prices, choose ``year=2022, price_basis="CP"``. A loose annual CSV or an
   inner ZIP also works. If several releases contain the same year and basis,
   pass the file or folder of the intended release.

   MARIO calculates production ``X`` by summing each industry's intermediate
   and final sales across destinations.

   Annual CSVs from earlier releases may carry their edition in the filename
   (for example ``ICIO2018_2012.csv``). The importer preserves regional
   product-tax rows, the source's value-added label, and direct purchases abroad.

.. mario-details:: Read the OECD R time-series distribution

   With base R installed and ``Rscript`` on PATH, place the OECD ``econZ`` and
   ``econOther`` flow bundles from one release in a directory. Pass that
   directory and a year, or point directly to its ``econZ`` file. The reader
   uses the labelled time-series objects to recover intermediate flows, final
   demand and value added. Coefficients and inverse matrices are derived data.

   .. code-block:: python

      db = mario.parse_oecd("/path/to/ICIO2023econZ.zip", year=2019)

   In the R objects, ``econVAexTAX`` is basic-price value added. The difference
   between ``econVA`` and ``econVAexTAX`` gives product taxes on intermediate
   inputs. When published total final demand differs from its available
   components, the difference is retained as ``FD_RESIDUAL``.

.. mario-details:: Parse one national OECD total-table IOT

   Use this when you want one national total table such as ``CZE2014ttl.csv``.

   .. code:: python

      db = mario.parse_oecd(
          path="/path/to/ITA2022ttl.csv",
          dataset="IOT",
      )

      db

.. mario-details:: Parse one OECD SUT directly from the SDMX API

   In principle, this workflow does not require a local ``path``, but it does require ``country=`` and ``year=``.

   At the moment we do **not** show an executable example in the documentation because the official OECD SDMX endpoint can intermittently refuse the request with HTTP errors such as ``403 Forbidden``. When that happens, the issue is upstream of MARIO’s SUT transformation logic and the parse cannot complete.

   For this reason, treat ``dataset="SUT"`` as temporarily unstable in the public docs until the OECD SDMX service becomes reliably accessible again.

   .. code:: python

      db = mario.parse_oecd(
          dataset="SUT",
          country="ITA",
          year=2022,
      )

      db

Attach ICIO Scope 1 emissions
-----------------------------

OECD publishes ICIO as economic tables. Its separate
`Greenhouse Gas Footprints (GHGFP) 2025 dataset <https://data-explorer.oecd.org/?snb=5&tm=GHGFP>`__
provides industry emissions. With ``extensions="ghg"``, MARIO downloads the
selected year and adds the Scope 1 row ``"GHG AR5 GWP-100"`` to ``E`` in
kt CO2e.
This supplies an environmental extension for the parsed ICIO table.

.. code-block:: python

   import mario

   db = mario.parse_oecd(
       path="/path/to/2011-2015.zip",
       year=2012,
       price_basis="PYP",
       extensions="ghg",
   )
   scope1 = db.E.loc["GHG AR5 GWP-100"]

Use ``ghg_path="/path/to/oecd_ghg_scope_2025.csv"`` to read a saved OECD
SDMX-CSV offline. Keep the CSV with your analysis to reproduce the same
observations. For example, the OECD provides this
`CSV for 2012 <https://sdmx.oecd.org/public/rest/data/OECD.STI.PIE,DSD_ICIO_GHG_SCOPE_2025@DF_ICIO_GHG_SCOPE_2025,1.0/all?startPeriod=2012&endPeriod=2012&dimensionAtObservation=AllDimensions&format=csvfile>`__.

The extension covers **1995–2022** for tables whose region and industry
codes match GHGFP. MARIO checks all industry coordinates and reports
mismatches. CP and PYP for the same year use the same physical emissions.
The `GHGFP 2025 notes <https://webfs-sti.oecd.org/files/STI-PIE/GHG/2025/GHGFP%202025%20edition%20supplementary%20notes.pdf>`__
refer to the `OECD methodology <https://www.oecd.org/en/publications/measuring-greenhouse-gas-footprints-in-global-production-networks_fc426ab9-en.html>`__,
which uses IPCC AR5 global warming potentials over 100 years. MARIO reads
the published CO2-equivalent total. Direct household emissions are unavailable
in this account and ``EY`` contains zeros. Inspect
``db.info["oecd_icio"]["extensions"]["ghg"]`` for source, year, scope and GWP basis.

For the annual 2026 ICIO Regular and Extended tables, ``extensions="ghg"``
aligns the economic tables to the GHGFP 2025 geography. MARIO aggregates the
twelve additional regional groups, Kenya, Mauritius and Zambia into the
economic ``ROW`` across producing industries and final demand. It then
attaches the published GHGFP emissions and issues a warning describing the
change in geography. The GHG metadata lists the regions combined into ROW
in ``row_aggregated_regions``. To require matching geography on input, use
``ghg_region_alignment="strict"``.

For a comparison between two years, see
:doc:`Structural decomposition analysis </user_guide/analysis/structural_decomposition>`.

Continue with :doc:`Inspect and query a database </user_guide/inspection/basic_inspections>`
or :doc:`Calculate matrices </user_guide/inspection/compute_matrices>`.

See the :func:`mario.parse_oecd` API reference for the complete signature.
