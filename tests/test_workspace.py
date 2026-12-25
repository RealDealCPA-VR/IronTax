import pytest

from irontax.errors import IronTaxError
from irontax.pipeline import resolve
from irontax.workspace import Workspace, case_name, generate_key, list_clients

CASE = {"id": "smith-2024", "tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000}}


def test_workspace_round_trip_plain(kb, tmp_path):
    ws = Workspace("smith", root=tmp_path, key="")
    ws.init()
    ws.save_case("smith-2024", CASE)
    assert ws.load_case("smith-2024") == CASE
    ws.save_work_product("smith-2024", resolve(CASE, kb))
    assert ws.load_work_product("smith-2024")["calculation"]["values"]["total_tax"] == 4019
    assert ws.files() == {"cases": ["smith-2024.json"], "work": ["smith-2024.json", "smith-2024.md"]}
    assert list_clients(tmp_path) == ["smith"]


@pytest.mark.parametrize("bad", ["../escape", "a/b", "", ".hidden", "x" * 65, "c:\\x"])
def test_ids_and_names_cannot_escape(tmp_path, bad):
    with pytest.raises(IronTaxError, match="invalid"):
        Workspace(bad, root=tmp_path, key="")
    ws = Workspace("ok", root=tmp_path, key="")
    with pytest.raises(IronTaxError, match="invalid"):
        ws.save_case(bad, CASE)


def test_encrypted_workspace(tmp_path):
    pytest.importorskip("cryptography")
    key = generate_key()
    ws = Workspace("jones", root=tmp_path, key=key)
    path = ws.save_case("c1", CASE)
    assert path.name == "c1.json.enc" and b"wages" not in path.read_bytes()
    assert ws.load_case("c1") == CASE
    with pytest.raises(IronTaxError, match="wrong key"):
        Workspace("jones", root=tmp_path, key=generate_key()).load_case("c1")
    with pytest.raises(IronTaxError, match="give the key"):
        Workspace("jones", root=tmp_path, key="").load_case("c1")
    with pytest.raises(IronTaxError, match="not a valid Fernet key"):
        Workspace("jones", root=tmp_path, key="not-a-key")


def test_case_name_falls_back_for_unsafe_ids():
    assert case_name(CASE, "x") == "smith-2024"
    assert case_name({"id": "../../etc"}, "fallback") == "fallback"
