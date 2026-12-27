"""Project-specific test names must survive isolation without opting in to project flags."""

import pytest

from backend.sandbox import Workspace
from backend.sandbox.collection import collection_settings
from backend.sandbox.collection import test_file_patterns as file_patterns


@pytest.mark.parametrize(
    ("name", "contents"),
    [
        ("pytest.toml", '[pytest]\npython_files = ["test_*.py", "*_spec.py"]'),
        (".pytest.toml", '[pytest]\npython_files = ["test_*.py", "*_spec.py"]'),
        ("pytest.ini", "[pytest]\npython_files = test_*.py '*_spec.py'"),
        (".pytest.ini", "[pytest]\npython_files =\n  test_*.py\n  *_spec.py"),
        ("pyproject.toml", '[tool.pytest]\npython_files = ["test_*.py", "*_spec.py"]'),
        ("pyproject.toml", '[tool.pytest.ini_options]\npython_files = "test_*.py *_spec.py"'),
        ("tox.ini", "[pytest]\npython_files = test_*.py *_spec.py"),
        ("setup.cfg", "[tool:pytest]\npython_files = test_*.py *_spec.py"),
    ],
)
def test_config_forms(tmp_path, name, contents):
    (tmp_path / name).write_text(contents, encoding="utf8")
    assert file_patterns(tmp_path) == ("test_*.py", "*_spec.py")
    assert collection_settings(tmp_path) == {"python_files": ("test_*.py", "*_spec.py")}


def test_precedence_and_no_merging(tmp_path):
    assert collection_settings(tmp_path) == {}
    assert file_patterns(tmp_path) == ()
    (tmp_path / "setup.cfg").write_text("[tool:pytest]\npython_files = *_spec.py")
    (tmp_path / "tox.ini").write_text("[tox]\nenvlist = py311")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "example"')
    assert file_patterns(tmp_path) == ("*_spec.py",)
    (tmp_path / ".pytest.ini").write_text("[pytest]\npython_functions = check_*")
    assert collection_settings(tmp_path) == {"python_functions": ("check_*",)}
    assert file_patterns(tmp_path) == ()
    (tmp_path / "pytest.ini").write_text("")
    assert collection_settings(tmp_path) == {}
    (tmp_path / "pytest.toml").write_text('[pytest]\npython_classes = ["Case[0-9]*"]')
    assert collection_settings(tmp_path) == {"python_classes": ("Case[0-9]*",)}


@pytest.mark.parametrize(
    "value",
    [
        "../*.py",
        r"..\*.py",
        "nested/*.py",
        "/tmp/*.py",
        r"C:\outside\*.py",
        "test_*.py --collect-only",
        "-p",
        "@args.txt",
        "test_[abc.py",
        "x" * 256,
        "* " * 2049,
        '"test_*.py -p"',
        "'unterminated",
        "",
    ],
)
def test_reject_unsupported_patterns_without_echo(tmp_path, value):
    (tmp_path / "pytest.ini").write_text(f"[pytest]\npython_files = {value}")
    for read in (collection_settings, file_patterns):
        with pytest.raises(ValueError, match=r"pytest\.ini python_files") as exc:
            read(tmp_path)
        if value:
            assert value not in str(exc.value)


@pytest.mark.parametrize(
    "contents",
    [
        '[tool.pytest]\npython_functions = "verify"',
        "[tool.pytest]\npython_functions = [4]",
        '[tool.pytest]\npython_functions = ["check"]\n[tool.pytest.ini_options]\naddopts = "-q"',
        "[tool.pytest.ini_options]\npython_files = [",
    ],
)
def test_fail_closed_on_ambiguous_or_invalid_toml(tmp_path, contents):
    (tmp_path / "pyproject.toml").write_text(contents)
    with pytest.raises(ValueError, match=r"pyproject\.toml"):
        collection_settings(tmp_path)


def test_combined_toml_patterns_have_a_size_limit(tmp_path):
    items = ", ".join(['"spec_*.py"'] * 500)
    (tmp_path / "pytest.toml").write_text(f"[pytest]\npython_files = [{items}]")
    with pytest.raises(ValueError, match="python_files exceeds"):
        collection_settings(tmp_path)


@pytest.mark.parametrize("kind", ["directory", "hardlink"])
def test_require_regular_unlinked_config_files(tmp_path, kind):
    config = tmp_path / "pytest.ini"
    if kind == "directory":
        config.mkdir()
    else:
        source = tmp_path / "another"
        source.touch()
        config.hardlink_to(source)
    with pytest.raises(ValueError, match="regular file without links"):
        collection_settings(tmp_path)


def test_collect_real_custom_names_without_project_addopts(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """[tool.pytest.ini_options]
python_files = ["test_*.py", "*_spec.py"]
python_classes = ["Test", "Case*"]
python_functions = ["test", "verify_*"]
addopts = "-p missing_plugin --collect-only"
testpaths = ["../not-a-test-dir"]
pythonpath = ["../not-a-module-dir"]
"""
    )
    assert collection_settings(tmp_path) == {
        "python_files": ("test_*.py", "*_spec.py"),
        "python_classes": ("Test", "Case*"),
        "python_functions": ("test", "verify_*"),
    }
    (tmp_path / "test_default.py").write_text("def test_default(): pass\n")
    (tmp_path / "legacy_spec.py").write_text(
        "class CaseOld:\n    def verify_boundary(self): assert False\n"
    )
    with Workspace(tmp_path) as workspace:
        result = workspace.run_pytest()
    assert result.passed == ["test_default.py::test_default"], result.output
    assert result.failed == ["legacy_spec.py::CaseOld::verify_boundary"], result.output
    assert result.returncode == 1
