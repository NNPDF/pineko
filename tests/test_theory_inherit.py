import pytest
import yaml
from click.testing import CliRunner

from pineko import configs, theory
from pineko.cli._base import command


@pytest.fixture
def two_theories(fake_configs, monkeypatch):
    """Theories 1 and 2 with one grid; only the first has the eko."""
    monkeypatch.setattr(configs, "configs", fake_configs)
    paths = fake_configs["paths"]
    for tid, scale in (("1", 10.0), ("2", 20.0)):
        for key in ("operator_cards", "ekos"):
            (paths[key] / tid).mkdir(parents=True)
        card = paths["operator_cards"] / tid / "GRID.yaml"
        card.write_text(yaml.safe_dump({"mugrid": [[scale, 5]], "configs": {}}))
    (paths["ekos"] / "1" / "GRID.tar").touch()
    monkeypatch.setattr(theory, "get_eko_names", lambda _grid, name: [name])
    monkeypatch.setattr(
        theory.TheoryBuilder,
        "iterate",
        lambda self, f, **kwargs: f("GRID", None, **kwargs),
    )
    return paths


def inherit(*args):
    return CliRunner().invoke(command, ["theory", "inherit-ekos", "1", "2", "D", *args])


def test_inherit_ekos(two_theories, monkeypatch):
    monkeypatch.setattr("pineko.cli.theory_.load_config", lambda _cfg: None)
    new = two_theories["ekos"] / "2" / "GRID.tar"
    # different scales
    res = inherit("--careful")
    assert isinstance(res.exception, AssertionError)
    assert "GRID differ" in str(res.exception)
    assert not new.exists()
    # not checked by default
    assert inherit().exit_code == 0
    assert new.is_symlink()
    new.unlink()
    # compatible
    cards = two_theories["operator_cards"]
    (cards / "2" / "GRID.yaml").write_text((cards / "1" / "GRID.yaml").read_text())
    assert inherit("--careful").exit_code == 0
    assert new.is_symlink()
