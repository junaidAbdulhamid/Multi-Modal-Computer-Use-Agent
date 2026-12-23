from __future__ import annotations

import pytest

from grounded.browser import TargetResolver
from tests.contracts.target_resolver_contract import (
    AMBIGUOUS,
    MISSING,
    UNIQUE,
    TargetResolverContract,
)
from tests.fakes.target_resolver import FakeTargetResolver

pytestmark = pytest.mark.integration


class TestFakeTargetResolver(TargetResolverContract):
    @pytest.fixture
    def resolver(self) -> TargetResolver:
        return FakeTargetResolver(
            {UNIQUE: "#submit", MISSING: "#does-not-exist", AMBIGUOUS: ".duplicate"}
        )
