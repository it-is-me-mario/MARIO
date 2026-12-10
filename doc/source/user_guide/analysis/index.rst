:summary: Calculate matrices and indicators, then inspect and explain their results.

Calculations and analysis
==========================

Start from an imported database. Request the quantities needed for your
analysis; MARIO resolves their dependencies.

.. toctree::
   :hidden:

   ../inspection/compute_matrices
   greenhouse_gases
   ghg_characterization
   supply_chains
   structural_paths
   structural_decomposition
   production_mix
   ../inspection/visualization

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - I want to
     - Guide
   * - Calculate output, coefficients or footprint matrices
     - :doc:`Calculate matrices <../inspection/compute_matrices>`
   * - Combine gas accounts into a GHG indicator
     - :doc:`Calculate greenhouse gas emissions <greenhouse_gases>`
   * - Understand the GHG indicator and its units
     - :doc:`GHG characterization and footprints <ghg_characterization>`
   * - Measure trade and embodied supply-chain content
     - :doc:`Trade and supply-chain analysis <supply_chains>`
   * - Identify individual upstream paths
     - :doc:`Structural path analysis <structural_paths>`
   * - Attribute changes in a footprint between two IOTs
     - :doc:`Structural decomposition analysis <structural_decomposition>`
   * - Read regional production shares
     - :doc:`Inspect production mixes <production_mix>`
   * - Plot a matrix or a prepared result
     - :doc:`Visualize results <../inspection/visualization>`

Follow complete GHG footprint and supply-chain workflows on the
`MARIO Tutorials site`_.

For numerical methods, memory use and solver selection, see
:doc:`Computation settings <../advanced/compute_settings>`.
The :doc:`matrix catalogue <../../reference/api_resolvable_matrices>` lists
available quantities, definitions and axes.
