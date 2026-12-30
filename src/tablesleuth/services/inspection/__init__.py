"""Reads the history, schemas and files of a table, and keeps them."""

from tablesleuth.services.inspection.inspect import INSPECT, Reporter, inspect, start
from tablesleuth.services.inspection.store import list_inspections, list_snapshots

__all__ = ["INSPECT", "Reporter", "inspect", "list_inspections", "list_snapshots", "start"]
