"""Top-level package for supermoon"""

from .core import (
    describe,
    localize,
    next_supermoon,
    next_supermoons,
    previous_supermoon,
    supermoons,
    supermoons_on_date,
    write_csv,
)

name = "supermoon"
__author__ = """Tony Rice"""
__email__ = "tony@rtphokie.org"
__version__ = "0.2.2"
__all__ = [
    "describe",
    "localize",
    "next_supermoon",
    "next_supermoons",
    "previous_supermoon",
    "supermoons",
    "supermoons_on_date",
    "write_csv",
]
