"""Connector registry for public job feed APIs."""

from __future__ import annotations

from typing import Any

import requests

from pipeline.connectors.adzuna import AdzunaConnector
from pipeline.connectors.arbeitnow import ArbeitnowConnector
from pipeline.connectors.ashby import AshbyConnector
from pipeline.connectors.base import BaseConnector
from pipeline.connectors.greenhouse import GreenhouseConnector
from pipeline.connectors.himalayas import HimalayasConnector
from pipeline.connectors.jobicy import JobicyConnector
from pipeline.connectors.lever import LeverConnector
from pipeline.connectors.pinpoint import PinpointConnector
from pipeline.connectors.remotive import RemotiveConnector
from pipeline.connectors.smartrecruiters import SmartRecruitersConnector
from pipeline.connectors.themuse import TheMuseConnector
from pipeline.connectors.usajobs import USAJobsConnector
from pipeline.connectors.workable import WorkableConnector

CONNECTOR_CLASSES: dict[str, type[BaseConnector]] = {
    "remotive": RemotiveConnector,
    "arbeitnow": ArbeitnowConnector,
    "usajobs": USAJobsConnector,
    "adzuna": AdzunaConnector,
    "themuse": TheMuseConnector,
    "himalayas": HimalayasConnector,
    "jobicy": JobicyConnector,
    "greenhouse": GreenhouseConnector,
    "lever": LeverConnector,
    "ashby": AshbyConnector,
    "smartrecruiters": SmartRecruitersConnector,
    "workable": WorkableConnector,
    "pinpoint": PinpointConnector,
}


def build_connectors(
    sources_config: dict[str, Any],
    only: list[str] | None = None,
    session: requests.Session | None = None,
) -> list[BaseConnector]:
    """Instantiate configured connectors, optionally filtering by name."""
    selected = {s.strip().lower() for s in only} if only else None
    connectors: list[BaseConnector] = []
    for name, cls in CONNECTOR_CLASSES.items():
        if selected is not None and name not in selected:
            continue
        cfg = sources_config.get(name, {})
        connectors.append(cls(cfg, session=session))
    return connectors


__all__ = [
    "BaseConnector",
    "CONNECTOR_CLASSES",
    "RemotiveConnector",
    "ArbeitnowConnector",
    "USAJobsConnector",
    "AdzunaConnector",
    "TheMuseConnector",
    "HimalayasConnector",
    "JobicyConnector",
    "GreenhouseConnector",
    "LeverConnector",
    "AshbyConnector",
    "SmartRecruitersConnector",
    "WorkableConnector",
    "PinpointConnector",
    "build_connectors",
]
