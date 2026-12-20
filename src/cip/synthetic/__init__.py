"""Synthetic messy customer data for demos and tests.

The generator is part of the repo so demos and tests stay reproducible (fixed seed).
It deliberately uses different column names, date formats, missing values and
duplicates across fictional tenants — the kind of mess real integrations hit.
"""

from cip.synthetic.generate import GENERATOR_SEED, generate_dataset

__all__ = ["GENERATOR_SEED", "generate_dataset"]
