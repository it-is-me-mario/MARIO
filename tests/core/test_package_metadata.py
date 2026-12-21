import ast

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
import pytest

from tests._paths import REPO_ROOT


def _setup_keyword(name):
    tree = ast.parse((REPO_ROOT / "setup.py").read_text(encoding="utf8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "setup":
            for keyword in node.keywords:
                if keyword.arg == name:
                    return ast.literal_eval(keyword.value)
    raise AssertionError(f"setup.py does not define {name!r}")


def test_pyarrow_is_installed_by_default_for_parquet_support():
    install_requires = _setup_keyword("install_requires")

    assert "pyarrow>=17" in install_requires


def test_nbformat_is_installed_by_default_for_plotly_notebook_rendering():
    install_requires = _setup_keyword("install_requires")

    assert "nbformat>=5.10.4" in install_requires


@pytest.mark.parametrize("version", ["3.11", "3.12", "3.13", "3.14"])
def test_package_declares_supported_python_runtime(version):
    assert version in SpecifierSet(_setup_keyword("python_requires"))


@pytest.mark.parametrize("version", ["3.10", "3.15"])
def test_package_excludes_unsupported_python_runtime(version):
    assert version not in SpecifierSet(_setup_keyword("python_requires"))


def test_cvxlab_11_and_python_314_share_a_dependency_solution():
    """The core and extras must admit CVXLab's pandas and 3.14-ready NumPy."""
    requirements = [*_setup_keyword("install_requires")]
    for extra in _setup_keyword("extras_require").values():
        requirements.extend(extra)
    compatible = {"cvxlab": "1.1.0", "pandas": "2.3.3", "numpy": "2.3.3"}
    found = set()
    for value in requirements:
        requirement = Requirement(value)
        if requirement.name in compatible:
            found.add(requirement.name)
            assert compatible[requirement.name] in requirement.specifier, value
        if requirement.name == "cvxlab":
            # Keep the minimum API version without pinning a release or series.
            assert all(spec.operator not in {"==", "===", "~=", "<", "<="}
                       for spec in requirement.specifier), value
    assert found == set(compatible)
