"""projects.toml 읽기."""
from depmap.snapshot import load_projects

BASE = 'id = "p"\nlabel = "P"\nrepo = "/r"\nref = "main"\nlock = "uv.lock"\npython = "/py"\n'


def test_services_default_to_empty(tmp_path):
    f = tmp_path / "projects.toml"
    f.write_text("[[project]]\n" + BASE)
    assert load_projects(f)[0].services == ()


def test_services_are_read(tmp_path):
    f = tmp_path / "projects.toml"
    f.write_text("[[project]]\n" + BASE + 'services = ["aichatter"]\n')
    assert load_projects(f)[0].services == ("aichatter",)
