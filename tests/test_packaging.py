"""The package installs on its own (TODO 7.7): every file the engine reads ships in the wheel, and the MCP server
names a missing argument instead of failing on it."""
import glob
import os
import tomllib

import pytest

from irontax import mcp_server

ROOT = os.path.join(os.path.dirname(__file__), "..")
PKG = os.path.join(ROOT, "src", "irontax")


def test_package_data_covers_every_data_file():
    # setuptools ships the .py modules of the package and the files the package-data patterns match; a data file the
    # patterns miss (a new knowledge folder, a GUI asset) would be absent from `pip install irontax`.
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
        patterns = tomllib.load(fh)["tool"]["setuptools"]["package-data"]["irontax"]
    shipped = {os.path.normpath(p) for pat in patterns
               for p in glob.glob(pat, root_dir=PKG, recursive=True) if os.path.isfile(os.path.join(PKG, p))}
    data = set()
    for d, dirs, files in os.walk(PKG):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        data |= {os.path.normpath(os.path.relpath(os.path.join(d, f), PKG)) for f in files if not f.endswith((".py", ".pyc"))}
    assert data and data <= shipped, sorted(data - shipped)[:10]
    for sub in os.listdir(PKG):   # a subpackage without __init__.py would not be found by setuptools
        path = os.path.join(PKG, sub)
        if os.path.isdir(path) and sub != "__pycache__" and glob.glob(os.path.join(path, "*.py")):
            assert os.path.isfile(os.path.join(path, "__init__.py")), sub


def test_a_missing_argument_is_named():
    with pytest.raises(ValueError, match="needs the argument"):
        mcp_server.call_tool("irontax_resolve", {"facts": {}})
    with pytest.raises(ValueError, match="unknown tool"):
        mcp_server.call_tool("irontax_nope", {})
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                           "params": {"name": "irontax_calculate", "arguments": {"tax_year": 2025, "facts": {}}}})
    assert r["result"]["isError"] and "targets" in r["result"]["content"][0]["text"]
