"""Tools related to evolution/eko."""

import copy
import hashlib
import json
import logging
import os
import pathlib
from importlib import metadata
from typing import Optional, Union

import eko
import numpy as np
import pineappl
import rich
import rich.box
import rich.panel
import yaml
from eko import basis_rotation
from eko.interpolation import XGrid
from eko.io import manipulate
from eko.io.types import ScaleVariationsMethod
from eko.matchings import Atlas, nf_default
from eko.quantities import heavy_quarks

from . import check, comparator, opcard_template, parser, version

logger = logging.getLogger(__name__)


def sv_scheme(tcard):
    """Infere the factorization scale_variation scheme to be used from the theory card.

    Parameters
    ----------
    tcard : dict
        theory card
    """
    modsv_list = {a.value for a in ScaleVariationsMethod}
    xif = tcard["XIF"]
    modsv = tcard["ModSV"]
    if np.isclose(xif, 1.0):
        if modsv in modsv_list:
            raise ValueError("ModSv is not None but xif is 1.0")
        return None
    # scheme C case
    if modsv not in modsv_list:
        return None
    return modsv


def construct_atlas(tcard):
    """Construct the atlas for heavy quarks matching.

    Parameters
    ----------
    tcard : dict
        theory card
    """
    masses = np.array([tcard["mc"], tcard["mb"], tcard["mt"]]) ** 2
    thresholds_ratios = np.array([tcard["kcThr"], tcard["kbThr"], tcard["ktThr"]]) ** 2
    for q in range(tcard["MaxNfPdf"] + 1, 6 + 1):
        thresholds_ratios[q - 4] = np.inf
    atlas = Atlas(
        matching_scales=heavy_quarks.MatchingScales(masses * thresholds_ratios),
        origin=(tcard["Q0"] ** 2, tcard["nf0"]),
    )
    return atlas


def check_grid_hash(grid_path):
    """Compute the MD5 hash of ``grid_path`` and verify it against a stored ``.txt`` file.

    Returns
    -------
    tuple[str, bool]
        ``(grid_hash, comes_from_online_grid)`` where ``comes_from_online_grid`` is
        ``True`` only if a matching ``.txt`` hash file was found.
    """
    grid_path_obj = pathlib.Path(grid_path).resolve()
    grid_hash = hashlib.md5(grid_path_obj.read_bytes()).hexdigest()

    # Check that the grid's hash agrees with the stored hash (if present)
    stem = grid_path_obj.name.removesuffix(f".{parser.EXT}")
    txt_path = grid_path_obj.parent / f"{stem}.txt"

    comes_from_online_grid = False
    if txt_path.is_file():
        # Stored format is "<name>-<md5_hex>.<EXT>"; MD5 hex digests contain no "-"
        content = txt_path.read_text().strip()
        stored_hash = content.removesuffix(f".{parser.EXT}").rsplit("-", 1)[-1]
        if stored_hash != grid_hash:
            raise ValueError(
                f"Grid hash mismatch for '{grid_path_obj.name}': "
                f"computed {grid_hash}, but stored hash in '{txt_path.name}' is {stored_hash}. "
                "Upload the grid to the theory server using the script in `theories_slim`, "
                f"or remove '{txt_path.name}' to run with a local grid."
            )
        comes_from_online_grid = True

    return grid_hash, comes_from_online_grid


def set_fktable_metadata(fktable, theory_meta, grid_path=None):
    """Store the common FK metadata and, if available, grid provenance."""
    fktable.set_metadata("pineko_version", version.__version__)
    fktable.set_metadata("theory_card", json.dumps(theory_meta))
    if grid_path is None:
        return

    grid_path_obj = pathlib.Path(grid_path).resolve()
    grid_hash, comes_from_online_grid = check_grid_hash(grid_path_obj)

    fktable.set_metadata("grid_hash", grid_hash)
    fktable.set_metadata("comes_from_online_grid", str(comes_from_online_grid))
    fktable.set_metadata("grid_theory", grid_path_obj.parent.name)
    fktable.set_metadata("grid_name", grid_path_obj.name)


def construct_empty_fktable(grid, theory_meta, fktable_path, grid_path=None):
    """Construct and write a structurally valid but numerically empty FK table.

    "Empty" means the FK table carries a single trivial order ``(0,0,0,0,0)``
    and no subgrid entries, so every bin evaluates to zero when convolved with
    any PDF.  The channel list, bin edges, convolution types, kinematics, and
    interpolation settings are copied from ``grid`` so that the result is
    compatible with the rest of the pipeline.

    This is the correct output in two situations that arise during evolution:

    - The input grid has **no orders at all** (e.g. a channel that is
      intentionally absent in a numerical FONLL workflow).
    - The input grid has orders but **all subgrids are empty** after applying
      the order mask (e.g. when all subgrids were explicitly zeroed), which
      causes ``evolve_info`` to return empty x / Q2 arrays that cannot be used
      to build interpolation grids.

    Parameters
    ----------
    gird : pineappl.grid.Grid
        a PineAPPL Grid object
    fktable_path : str
        target path for convolved grid
    theory_meta: dict
        a dictionary containing the theory metadata

    Returns
    -------
    fktable : pineappl.fk_table.FkTable
        The empty FK table that was written to ``fktable_path``.
    """
    empty_order = pineappl.boc.Order(0, 0, 0, 0, 0)
    empty_grid = pineappl.grid.Grid(
        pid_basis=grid.pid_basis,
        channels=[pineappl.boc.Channel(c) for c in grid.channels()],
        orders=[empty_order],
        bins=grid.bwfl(),
        convolutions=grid.convolutions,
        interpolations=grid.interpolations,
        kinematics=grid.kinematics,
        scale_funcs=grid.scales,
    )
    fktable = pineappl.fk_table.FkTable(empty_grid)
    set_fktable_metadata(fktable, theory_meta, grid_path=grid_path)
    fktable.write_lz4(str(fktable_path))
    return fktable


def get_convolution_suffix(convolution: pineappl.convolutions.Conv) -> str:
    """Get the correct suffix for a given convolution.

    Accounts for all possible combinations of (PDF, FF)⊗(Unpolarized, Polarized).
    If the convolution is PDF⊗Unpolarized (which is the default in NNPDF), then
    the suffix is an empty string (for legacy purposes).

    Parameters
    ----------
    convolution: pineappl.convolutions.Conv
        a PineAPPL object containing the information on the convolution

    Returns
    -------
    suffix: str
        string containing the correct suffix
    """
    suffix = ""
    if convolution.convolution_types.polarized:
        suffix += "_polarized"
    if convolution.convolution_types.time_like:
        suffix += "_time_like"
    return suffix


def write_operator_card_from_file(
    pineappl_path: os.PathLike,
    card_path: os.PathLike,
    tcard: dict,
    ipd=4,
    iil=True,
    invexp=True
):
    """Generate operator card for a grid.

    Parameters
    ----------
    pineappl_path : str or os.PathLike
        path to grid to evolve
    card_path : str or os.PathLike
        target path
    tcard: dict
        theory card for the run
    ipd:
        interpolation polynomial degree, taken from cli.
        Set to default value
    iil:
        interpolation is log, taken from cli.
        Set to default value
    int_cores:
        number of integration cores, taken
        from cli. Set to default value

    Returns
    -------
    x_grid : np.ndarray
        written x grid
    q2_grid : np.ndarray
        written Q2 grid

    """
    # raise in python rather then rust
    if not pathlib.Path(pineappl_path).exists():
        raise FileNotFoundError(pineappl_path)
    check_grid_hash(pineappl_path)
    pineappl_grid = pineappl.grid.Grid.read(pineappl_path)
    pineappl_grid.optimize()
    return write_operator_card(pineappl_grid, card_path, tcard, ipd, iil, invexp)


def dump_card(
    card_path: Union[str, os.PathLike],
    operators_card: dict,
    convolution: pineappl.convolutions.Conv,
) -> None:
    """Set polarization and dump operator cards.

    Parameters
    ----------
    card_path : str or os.PathLike
        target path
    operators_card : dict
        operators card to dump
    convolution : pineappl.convolutions.Conv
        the type of convolution
    """
    op_to_dump = copy.deepcopy(operators_card)
    op_to_dump["configs"]["polarized"] = convolution.convolution_types.polarized
    op_to_dump["configs"]["time_like"] = convolution.convolution_types.time_like

    suffix = get_convolution_suffix(convolution)
    card_path = card_path.parent / f"{card_path.stem}{suffix}.yaml"
    with open(card_path, "w", encoding="UTF-8") as f:
        yaml.safe_dump(op_to_dump, f)
        pineko_version = metadata.version("pineko")
        f.write(f"# {pineko_version=}")

    if card_path.exists():
        rich.print(
            f"[green]Success:[/] Wrote card with {len(operators_card['mugrid'])} Q2 points to {card_path}"
        )


def write_operator_card(
    pineappl_grid: pineappl.grid.Grid,
    card_path: Union[str, os.PathLike],
    tcard: dict,
    ipd,
    iil,
    invexp
):
    """Generate operator card for this grid.

    Parameters
    ----------
    pineappl_grid : pineappl.grid.Grid
        grid to evolve
    card_path : str or os.PathLike
        target path
    tcard: dict
        theory card for the run, since some information in EKO is now required
        in operator card, but before was in the theory card
    ipd:
        interpolation polynomial degree, taken from cli
    iil:
        interpolation is log, taken from cli
    invexp:
        expanded inversion method, taken from cli

    Returns
    -------
    x_grid : np.ndarray
        written x grid
    q2_grid : np.ndarray
        written Q2 grid

    """
    # Add a +1 to the orders for the difference in convention between nnpdf and pineappl
    # NB: This would not happen for nFONLL
    is_fns = int(check.is_fonll_mixed(tcard["FNS"], pineappl_grid.convolutions))
    max_as = 1 + tcard["PTO"] + is_fns
    max_al = 1 + tcard["QED"]
    # ... in order to create a mask ...
    order_mask = pineappl.boc.Order.create_mask(
        pineappl_grid.orders(), max_as, max_al, True
    )
    # ... to get the x and muF grids for the eko
    evol_info = pineappl_grid.evolve_info(order_mask)
    muf2_grid = evol_info.fac1
    operators_card = {}
    operators_card["configs"] = {}
    sv_method = sv_scheme(tcard)
    xif = 1.0 if sv_method is not None else tcard["XIF"]
    # update scale variation method
    operators_card["configs"]["scvar_method"] = sv_scheme(tcard)
    operators_card["configs"]["ev_op_max_order"] = opcard_template.CONSTANTS["configs"][
        "ev_op_max_order"
    ]
    operators_card["debug"] = opcard_template.CONSTANTS["debug"]
    operators_card["init"] = (tcard["Q0"], tcard["nf0"])
    # setting the parameters from the cli
    operators_card["configs"]["interpolation_polynomial_degree"] = ipd
    operators_card["configs"]["interpolation_is_log"] = iil
    operators_card["configs"]["n_integration_cores"] = 1
    if opcard_template.CONSTANTS["init"] is not None and opcard_template.CONSTANTS[
        "init"
    ] != (
        tcard["Q0"],
        tcard["nf0"],
    ):
        logger.warning(
            f"Warning! Q0 and nf0 from your theory are different "
            f"than default settings ({tcard['Q0']}, {tcard['nf0']} vs "
            f"{opcard_template.CONSTANTS['init']}). Check if this is really what you want!"
        )

    q2_grid = (xif * xif * muf2_grid).tolist()
    # If we are producing nFONLL FKs we need to look to NfFF...
    if check.is_num_fonll(tcard["FNS"]):
        nf = tcard["NfFF"]
        operators_card["mugrid"] = [(float(np.sqrt(q2)), int(nf)) for q2 in q2_grid]
    else:
        atlas = construct_atlas(tcard)
        operators_card["mugrid"] = [
            (float(np.sqrt(q2)), nf_default(q2, atlas)) for q2 in q2_grid
        ]
    if "integrability_version" in pineappl_grid.metadata:
        x_grid = evol_info.x1
        x_grid = np.append(x_grid, 1.0)
        operators_card["configs"]["interpolation_polynomial_degree"] = 1
        operators_card["xgrid"] = x_grid.tolist()
    else:
        operators_card["xgrid"] = opcard_template.xgrid

    # Add the version of eko and pineko to the operator card
    # using importlib.metadata.version to get the correct tag in editable mode
    operators_card["eko_version"] = metadata.version("eko")

    # Choose the evolution method according to the theory if the key is included
    if "ModEv" not in tcard:
        raise ValueError("Evolution method not set in theory card")
    if "IterEv" not in tcard and tcard["ModEv"] == "EXA":
        raise ValueError("EXA used but IterEv not found in the theory card")

    if tcard["ModEv"] == "TRN":
        if tcard.get("IterEv", 1) > 1:
            raise ValueError(
                f"Truncated evolution method does not support number of iterations > 1, but IterEv={tcard['IterEv']} was specified in theory card"
            )
        operators_card["configs"]["evolution_method"] = "truncated"
        # TODO: we impose a default for ev_op_iterations and inversion_method
        # now, but we may at later point allow the user to choose (e.g. via CLI)
        operators_card["configs"]["ev_op_iterations"] = 1
        operators_card["configs"]["inversion_method"] = "expanded"
    elif tcard["ModEv"] == "EXA":
        operators_card["configs"]["evolution_method"] = "iterate-exact"
        operators_card["configs"]["ev_op_iterations"] = tcard["IterEv"]
        operators_card["configs"]["inversion_method"] = "exact"
    else:
        raise ValueError(f"Unknown or unsupported evolution method: '{tcard['ModEv']}'")

    if invexp:
        operators_card["configs"]["inversion_method"] = "expanded"

    # Get the types of convolutions required for this Grid
    convolutions = pineappl_grid.convolutions

    for conv in convolutions:
        dump_card(card_path, operators_card, conv)
    return operators_card["xgrid"], q2_grid


def evolve_grid(
    grid: pineappl.grid.Grid,
    operators: list,
    fktable_path: str,
    max_as: int,
    max_al: int,
    xir: float,
    xif: float,
    xia: float,
    theory_meta: dict,
    assumptions="Nf6Ind",
    comparison_pdfs: Optional[list[str]] = None,
    min_as=None,
    grid_path: Optional[os.PathLike] = None,
):
    """Convolute grid with EKO from file paths.

    Parameters
    ----------
    grid : pineappl.grid.Grid
        unconvolved grid
    operators : list(eko.EKO)
        list of evolution operators
    fktable_path : str
        target path for convolved grid
    max_as : int
        maximum power of strong coupling
    max_al : int
        maximum power of electro-weak coupling
    xir : float
        renormalization scale variation
    xif : float
        factorization scale variation
    xia : float
        fragmentation scale variation
    theory_metadata: dict
        card containing the theory parameters
    assumptions : str
        assumptions on the flavor dimension
    comparison_pdfs : list(str) or None
        if given, a comparison table (with / without evolution) will be printed
    min_as: None or int
        minimum power of strong coupling
    grid_path : str or os.PathLike or None
        path to the grid file, used to store grid hash metadata

    Returns
    -------
    grid : pineappl.grid.Grid
        The original unconvolved grid, returned unchanged.
    fktable : pineappl.fk_table.FkTable
        The evolved FK table written to ``fktable_path``.  If the grid has no
        orders, or if all subgrids are absent, an empty FK table is returned
        instead (see :func:`construct_empty_fktable`).
    comparison : pd.DataFrame or None
        Bin-by-bin comparison of the grid and FK table predictions, produced
        when ``comparison_pdfs`` is given.  Always ``None`` for empty FK
        tables, since there is nothing to compare.
    """
    # A grid with no orders is a valid input for some workflows. In that case we
    # cannot build evolution kinematics, so we directly emit an empty FK table.
    if len(grid.orders()) == 0:
        fktable = construct_empty_fktable(
            grid, theory_meta, fktable_path, grid_path=grid_path
        )
        return grid, fktable, None

    order_mask = pineappl.boc.Order.create_mask(grid.orders(), max_as, max_al, True)
    if min_as is not None and min_as > 1:
        # If using min_as, we want to ignore only orders below that (e.g., if min_as=2
        # and max_as=3, we want NNLO and NLO)
        ignore_orders = pineappl.boc.Order.create_mask(
            grid.orders(), min_as - 1, max_al, True
        )
        order_mask ^= ignore_orders

    evol_info = grid.evolve_info(order_mask)
    x_grid = evol_info.x1
    if "integrability_version" in grid.metadata:
        x_grid = np.append(x_grid, 1.0)

    muf2_grid = evol_info.fac1
    mur2_grid = evol_info.ren1

    # `evolve_info` returns empty arrays when all subgrids are absent. However,
    # `XGrid` requires at least 2 points, otherwise it panics. In this case, we
    # simply return an empty FK table instead.
    if (len(x_grid) < 2) or (len(muf2_grid) == 0) or (len(mur2_grid) == 0):
        fktable = construct_empty_fktable(
            grid, theory_meta, fktable_path, grid_path=grid_path
        )
        return grid, fktable, None

    xif = 1.0 if operators[0].operator_card.configs.scvar_method is not None else xif
    tcard = operators[0].theory_card
    opcard = operators[0].operator_card

    # PineAPPL wants alpha_s = 4*pi*a_s
    # remember that we already accounted for xif in the opcard generation
    evmod = eko.couplings.couplings_mod_ev(opcard.configs.evolution_method)
    # Couplings ask for the square of the masses
    thresholds_ratios = np.power(tcard.heavy.matching_ratios, 2.0)
    sc = eko.couplings.Couplings(
        tcard.couplings,
        tcard.order,
        evmod,
        masses=[(x.value) ** 2 for x in tcard.heavy.masses],
        hqm_scheme=tcard.heavy.masses_scheme,
        thresholds_ratios=thresholds_ratios.tolist(),
    )
    # To compute the alphas values we are first reverting the factorization scale shift
    # and then obtaining the renormalization scale using xir.
    ren_grid2 = xir * xir * mur2_grid
    if check.is_num_fonll(theory_meta["FNS"]):
        nfgrid = [int(theory_meta["NfFF"]) for _ in mur2_grid]
    else:
        q2mur_grid = (xir * xir * mur2_grid).tolist()
        atlas = construct_atlas(theory_meta)
        nfgrid = [nf_default(q2, atlas) for q2 in q2mur_grid]
    alphas_values = [
        4.0 * np.pi * sc.a_s(mur2, nf_to=nf) for mur2, nf in zip(ren_grid2, nfgrid)
    ]

    def prepare(operator, convolution_types):
        """Match the raw operator with its relevant metadata."""
        for (q2, _), op in operator.items():
            # reshape the x-grid output
            op = manipulate.xgrid_reshape(
                op,
                operator.xgrid,
                opcard.configs.interpolation_polynomial_degree,
                targetgrid=XGrid(x_grid),
            )
            # rotate the input to evolution basis
            op = manipulate.to_evol(op, source=True)
            check.check_grid_and_eko_compatible(grid, x_grid, q2, xif, max_as, max_al)
            info = pineappl.evolution.OperatorSliceInfo(
                fac0=operator.mu20,
                fac1=q2,
                x0=operator.xgrid.tolist(),
                x1=x_grid.tolist(),
                pids0=basis_rotation.evol_basis_pids,
                pids1=basis_rotation.flavor_basis_pids,
                pid_basis=pineappl.pids.PidBasis.Evol,
                convolution_types=convolution_types,
            )
            yield (info, op.operator)

    # NOTE: PineAPPL knows which EKO should be used for a given convolution type because of
    # the information passed in the `OperatorSliceInfo`, so a strict ordering is not mandatory
    slices = [
        prepare(o, c.convolution_types) for o, c in zip(operators, grid.convolutions)
    ]

    # Perform the arbitrary many evolutions
    fktable = grid.evolve(
        slices=slices,
        order_mask=order_mask,
        xi=(xir, xif, xia),
        ren1=ren_grid2,
        alphas=alphas_values,
    )

    rich.print(f"Optimizing for {assumptions}")
    fktable.optimize(pineappl.fk_table.FkAssumptions(assumptions))
    fktable.set_metadata("eko_version", operators[0].metadata.version)
    fktable.set_metadata("eko_theory_card", json.dumps(operators[0].theory_card.raw))

    for idx, operator in enumerate(operators):
        suffix = "" if idx == 0 else f"_{idx}"
        fktable.set_metadata(
            f"eko_operator_card{suffix}", json.dumps(operator.operator_card.raw)
        )

    set_fktable_metadata(fktable, theory_meta, grid_path=grid_path)

    # compare before/after
    comparison = None
    if comparison_pdfs is not None:
        scales = (xir, xif, xia)
        comparison = comparator.compare(
            grid, fktable, max_as, max_al, comparison_pdfs, scales
        )
        fktable.set_metadata("results_fk", comparison.to_string())
        for idx, pdf in enumerate(comparison_pdfs):
            fktable.set_metadata(f"results_fk_pdfset{idx}", str(pdf))
    # write
    fktable.write_lz4(str(fktable_path))
    return grid, fktable, comparison
