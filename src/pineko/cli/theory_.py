"""'theory' mode of CLI."""

import sys

import rich
import rich_click as click

from .. import theory
from ._base import command, config_option, load_config


@command.group("theory")
@config_option
def theory_(cfg):
    """Detect amd load configuration file."""
    load_config(cfg)


@theory_.command()
@click.argument("source_theory_id", type=click.INT)
@click.argument("target_theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--overwrite", is_flag=True, help="Allow files to be overwritten")
def inherit_grids(source_theory_id, target_theory_id, datasets, overwrite):
    """Inherit grids for datasets from one theory to another."""
    theory.TheoryBuilder(source_theory_id, datasets, overwrite=overwrite).inherit_grids(
        target_theory_id
    )


@theory_.command()
@click.argument("theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--overwrite", is_flag=True, help="Allow files to be overwritten")
@click.option(
    "--ipd", default=4, show_default=True, help="interpolation polynomial degree"
)
@click.option("--iil", default=True, show_default=True, help="interpolation is log")
def opcards(theory_id, datasets, overwrite, ipd, iil):
    """Write EKO card for all FK tables in all datasets."""
    theory.TheoryBuilder(theory_id, datasets, overwrite=overwrite).opcards(
        ipd=ipd, iil=iil
    )


@theory_.command()
@click.argument("theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--silent", is_flag=True, help="Suppress logs")
@click.option(
    "-cl",
    "--clear-logs",
    is_flag=True,
    help="Erease previos logs (instead of appending)",
)
@click.option("--overwrite", is_flag=True, help="Allow files to be overwritten")
@click.option(
    "--int-cores", default=1, show_default=True, help="number of integration cores"
)
def ekos(theory_id, datasets, silent, clear_logs, overwrite, int_cores):
    """Compute EKOs for all FK tables in all datasets."""
    theory.TheoryBuilder(
        theory_id, datasets, silent=silent, clear_logs=clear_logs, overwrite=overwrite
    ).ekos(int_cores=int_cores)


@theory_.command()
@click.argument("source_theory_id", type=click.INT)
@click.argument("target_theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--overwrite", is_flag=True, help="Allow files to be overwritten")
def inherit_ekos(source_theory_id, target_theory_id, datasets, overwrite):
    """Inherit ekos from one theory to another."""
    theory.TheoryBuilder(source_theory_id, datasets, overwrite=overwrite).inherit_ekos(
        target_theory_id
    )


@theory_.command()
@click.argument("theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option(
    "--pdfs",
    "-p",
    default=None,
    type=click.STRING,
    help="List of PDF sets to be used for comparison; single string where sets are separated by commas",
)
@click.option("--silent", is_flag=True, help="Suppress logs with comparison")
@click.option(
    "-cl",
    "--clear-logs",
    is_flag=True,
    help="Erease previos logs (instead of appending)",
)
@click.option("--overwrite", is_flag=True, help="Allow files to be overwritten")
def fks(theory_id, datasets, pdfs, silent, clear_logs, overwrite):
    """Compute FK tables in all datasets."""
    pdfs = pdfs.split(",") if pdfs is not None else pdfs
    theory.TheoryBuilder(
        theory_id, datasets, silent=silent, clear_logs=clear_logs, overwrite=overwrite
    ).fks(pdfs)


@theory_.command()
@click.argument("theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--flavors", "-f", default=5, help="Number of active flavors")
def ren_sv_grids(theory_id, datasets, flavors):
    """Construct new grids with renormalization scale variations included."""
    theory.TheoryBuilder(theory_id, datasets).construct_ren_sv_grids(flavors)


@theory_.command("check")
@click.argument("theory_id", type=click.INT)
@click.argument("datasets", type=click.STRING, nargs=-1)
@click.option("--ekos", "check_ekos", is_flag=True, help="Only check EKO files")
@click.option("--fks", "check_fks", is_flag=True, help="Only check FK table files")
def check_cmd(theory_id, datasets, check_ekos, check_fks):
    """Check whether EKOs and FK tables exist for all datasets."""
    if not check_ekos and not check_fks:
        check_ekos = True
        check_fks = True
    res = theory.TheoryBuilder(theory_id, datasets).check(
        check_ekos=check_ekos, check_fks=check_fks
    )
    if res.ok:
        rich.print("[green]Success:[/] All requested files exist.")
        return
    for label, missing_map in (
        ("grids", res.missing_grids),
        ("EKOs", res.missing_ekos),
        ("FK tables", res.missing_fks),
    ):
        for ds, paths in missing_map.items():
            rich.print(f"[red]Missing {label}[/] for {ds}:")
            for p in paths:
                rich.print(f"  - {p}")
    sys.exit(1)
