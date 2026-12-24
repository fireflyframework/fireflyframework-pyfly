# Copyright 2026 Firefly Software Foundation.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""The names of the logging settings, which fall back to a default instead of stopping the application."""

from __future__ import annotations

import logging

from pyfly.config.properties.logging import LoggingProperties

FORMATS = ("console", "json", "logfmt")

_logger = logging.getLogger(__name__)


def warn_of_unknown_names(props: LoggingProperties) -> None:
    """Say which format or level of *props* nobody knows, and what is used instead. Called once logging works."""
    if props.format.lower() not in FORMATS:
        _logger.warning("Unknown pyfly.logging.format %r; choose console, json or logfmt. It is console.", props.format)
    known = logging.getLevelNamesMapping()
    for name, level in props.level.items():
        if str(level).upper() not in known:
            _logger.warning("Unknown pyfly.logging.level.%s %r; it is INFO.", name, level)
