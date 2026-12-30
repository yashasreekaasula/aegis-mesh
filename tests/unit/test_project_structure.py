from importlib import import_module

import pytest


MODULES = [
    "aegis_mesh",
    "aegis_mesh.api",
    "aegis_mesh.core",
    "aegis_mesh.agents",
    "aegis_mesh.orchestration",
    "aegis_mesh.governance",
    "aegis_mesh.risk",
    "aegis_mesh.verification",
    "aegis_mesh.tools",
    "aegis_mesh.evaluation",
    "aegis_mesh.schemas",
    "aegis_mesh.database",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_module_import(module_name: str) -> None:
    module = import_module(module_name)

    assert module.__name__ == module_name
    assert module.__file__ is not None