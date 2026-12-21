Installation
============

1. Create and activate a clean Python environment.

   .. code-block:: bash

      conda create -n mario python=3.12
      conda activate mario

2. Install MARIO.

   Install the published package from PyPI.

   .. code-block:: bash

      pip install mariopy

   .. note::

      The development version supports **Python 3.11–3.14**
      (``>=3.11,<3.15``), with CVXLab 1.1 and pandas 2.3 in one environment.
      Its CVXLab requirement is ``cvxlab>=1.1``, with no upper version bound.
      Published MARIO 1.3.6 supports Python 3.11–3.13 and requires
      CVXLab 1.0.1b1. To test the newer combination before its release,
      install a checkout of the development version with
      ``python -m pip install .`` instead of installing 1.3.6 from PyPI.

When using CVXLab alongside MARIO, install both in the active environment and
run ``python -m pip check`` to check their dependencies. Specifying an
incompatible version of either package in the same install command causes pip
to reject the combination. Installing them in separate commands can replace
an existing dependency and leave the environment inconsistent.

Test the installation
---------------------

Load the packaged test database in a new Python session:

.. code-block:: python

   import mario
   db = mario.load_test("IOT")
   print(db)

If this runs without errors, the installation is working and MARIO can load
the packaged test database.
