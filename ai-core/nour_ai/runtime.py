"""Builds providers and the router from configuration (shared by the daemon and the CLI)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from . import config, connectivity, providers
from .router import Router

log = logging.getLogger("nour")


def build_providers(cfg: config.Config):
    local = providers.LocalProvider(cfg.local_url, cfg.local_model)
    cloud = []
    for spec in cfg.cloud:
        if not spec.enabled:
            continue
        try:
            cloud.append(providers.build(spec))
        except Exception as e:  # e.g. SDK missing: keep running without that provider
            log.warning("cloud provider %s disabled: %s", spec.name, e)
    return local, cloud


def build_router(cfg: config.Config, is_online: Callable[[], bool] | None = None) -> Router:
    local, cloud = build_providers(cfg)
    return Router(cfg.mode, local, cloud, is_online or (lambda: connectivity.is_online(cfg.connectivity_hosts)))


def open_archive(cfg: config.Config, with_classifier: bool = True):
    from .archive import Archive
    from .archive.ai import OllamaEmbedder, make_classifier
    local = providers.LocalProvider(cfg.local_url, cfg.local_model)
    ready = local.available()
    if not ready:
        log.warning("local model runtime is not running: keyword search only")
    return Archive(
        Path(cfg.archive_db).expanduser(),
        embedder=OllamaEmbedder(cfg.local_url, cfg.embed_model) if ready else None,
        classifier=make_classifier(local) if (ready and with_classifier and cfg.auto_classify) else None,
        min_similarity=cfg.min_similarity,
    )
