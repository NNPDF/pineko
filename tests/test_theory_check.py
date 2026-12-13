import pineappl
import yaml
from click.testing import CliRunner

from pineko import configs, parser, scaffold, theory
from pineko.cli._base import command


def _write_minimal_grid(path, polarized=False):
    grid = pineappl.grid.Grid(
        pineappl.pids.PidBasis.Pdg,
        [pineappl.boc.Channel([([21], 1.0)])],
        [pineappl.boc.Order(0, 0, 0, 0, 0)],
        pineappl.boc.BinsWithFillLimits.from_fill_limits([0.0, 1.0]),
        [
            pineappl.convolutions.Conv(
                pineappl.convolutions.ConvType(polarized=polarized, time_like=False),
                2212,
            )
        ],
        [
            pineappl.interpolation.Interp(
                1e2,
                1e3,
                4,
                1,
                pineappl.interpolation.ReweightingMethod.NoReweight,
                pineappl.interpolation.MappingMethod.ApplGridH0,
                pineappl.interpolation.InterpolationMethod.Lagrange,
            ),
            pineappl.interpolation.Interp(
                1e-2,
                1.0,
                4,
                1,
                pineappl.interpolation.ReweightingMethod.NoReweight,
                pineappl.interpolation.MappingMethod.ApplGridF2,
                pineappl.interpolation.InterpolationMethod.Lagrange,
            ),
        ],
        [pineappl.boc.Kinematics.Scale(0), pineappl.boc.Kinematics.X(0)],
        pineappl.boc.Scales(
            pineappl.boc.ScaleFuncForm.Scale(0),
            pineappl.boc.ScaleFuncForm.Scale(0),
            pineappl.boc.ScaleFuncForm.NoScale(0),
        ),
    )
    grid.write_lz4(str(path))


def test_theory_check_ekos_and_fks(tmp_path, fake_configs, monkeypatch):
    scaffold.set_up_project(fake_configs)
    monkeypatch.setattr(configs, "configs", fake_configs)

    theory_id = 400
    grids_dir = fake_configs["paths"]["grids"] / str(theory_id)
    ekos_dir = fake_configs["paths"]["ekos"] / str(theory_id)
    fks_dir = fake_configs["paths"]["fktables"] / str(theory_id)
    grids_dir.mkdir(parents=True)
    ekos_dir.mkdir(parents=True)
    fks_dir.mkdir(parents=True)

    _write_minimal_grid(grids_dir / f"grid_a.{parser.EXT}", polarized=False)
    _write_minimal_grid(grids_dir / f"grid_b.{parser.EXT}", polarized=True)
    (fake_configs["paths"]["ymldb"] / "DS_MULTI.yaml").write_text(
        yaml.safe_dump({"operation": None, "operands": [["grid_a", "grid_b"]]})
    )

    tb = theory.TheoryBuilder(theory_id, ["DS_MULTI"])
    res = tb.check()
    assert not res.ok
    assert res.missing_ekos["DS_MULTI"] == [
        ekos_dir / "grid_a.tar",
        ekos_dir / "grid_b_polarized.tar",
    ]
    assert res.missing_fks["DS_MULTI"] == [
        fks_dir / f"grid_a.{parser.EXT}",
        fks_dir / f"grid_b.{parser.EXT}",
    ]

    # Partial completion: create grid_a files and verify CLI exit codes
    (ekos_dir / "grid_a.tar").write_text("eko")
    (fks_dir / f"grid_a.{parser.EXT}").write_text("fk")

    monkeypatch.setattr("pineko.cli.theory_.load_config", lambda cfg: None)
    runner = CliRunner()

    res_cli = runner.invoke(command, ["theory", "check", "400", "DS_MULTI"])
    assert res_cli.exit_code == 1
    output = res_cli.output.replace("\n", "")
    assert "grid_b_polarized.tar" in output
    assert f"grid_b.{parser.EXT}" in output

    # Complete EKOs only -> --ekos succeeds while --fks still fails
    (ekos_dir / "grid_b_polarized.tar").write_text("eko")
    assert (
        runner.invoke(
            command, ["theory", "check", "400", "DS_MULTI", "--ekos"]
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            command, ["theory", "check", "400", "DS_MULTI", "--fks"]
        ).exit_code
        == 1
    )

    # Complete all FK tables -> full check succeeds
    (fks_dir / f"grid_b.{parser.EXT}").write_text("fk")
    res_ok = runner.invoke(command, ["theory", "check", "400", "DS_MULTI"])
    assert res_ok.exit_code == 0
    assert "All requested files exist" in res_ok.output


def test_theory_check_missing_grid_nnpdf_mode(fake_configs, monkeypatch):
    scaffold.set_up_project(fake_configs)
    monkeypatch.setattr(configs, "configs", fake_configs)
    monkeypatch.setattr(
        theory, "read_grids_from_nnpdf", lambda ds, cfg: [f"missing_grid.{parser.EXT}"]
    )

    res = theory.TheoryBuilder(400, ["DS_NNPDF"]).check()
    assert not res.ok
    assert res.missing_grids["DS_NNPDF"] == [
        fake_configs["paths"]["grids"] / "400" / f"missing_grid.{parser.EXT}"
    ]
    assert res.missing_fks["DS_NNPDF"] == [
        fake_configs["paths"]["fktables"] / "400" / f"missing_grid.{parser.EXT}"
    ]
