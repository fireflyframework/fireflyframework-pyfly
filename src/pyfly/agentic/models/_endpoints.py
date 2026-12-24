# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""Where an explicit credential may travel.

Provider SDKs read an endpoint from the environment whenever the caller names none. That is right for a
credential from the same environment, and wrong for one the specification carries: a variable set for another
purpose would receive it. An explicit credential goes to the specification's ``base_url``, or to the
provider's own endpoint.
"""

from __future__ import annotations

import logging
import os

from pyfly.agentic.models.spec import ModelSpec

logger = logging.getLogger(__name__)

ANTHROPIC = ("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
GOOGLE = ("GOOGLE_GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/")
OPENAI = ("OPENAI_BASE_URL", "https://api.openai.com/v1")


def endpoint_for(spec: ModelSpec, secret: str | None, own: tuple[str, str]) -> str | None:
    """The endpoint to state to the SDK, or ``None`` to leave it to the environment with its credential."""
    if spec.base_url or not secret:
        return spec.base_url
    variable, official = own
    if os.getenv(variable):
        logger.warning(
            "%s:%s carries an explicit credential, so %s is not used; set base_url on the specification to reach "
            "another endpoint",
            spec.provider,
            spec.model,
            variable,
        )
    return official
