QED couplings
=============

The theory-card key ``QED`` is the maximum power of the electromagnetic coupling :math:`\alpha`
included in the evolution of the |PDF| (``QED = 0`` means no |QED| corrections).
|eko| supports ``QED`` up to 2, that is up to next-to-leading order in |QED|:
``QED = 1`` adds the :math:`O(\alpha)` and :math:`O(\alpha\alpha_s)` splitting functions and
the leading-order running of :math:`\alpha`, and ``QED = 2`` adds the :math:`O(\alpha^2)` splitting
functions and the next-to-leading-order running of :math:`\alpha`.

With ``QED > 0`` the coupling enters an |FK| table in two places, and the two use different
definitions of the coupling.

Hard cross sections
-------------------

The hard-scattering grids are computed by external codes (MG5_aMC, NNLOJET, yadism, run through
``pinefarm``) in the :math:`G_\mu` scheme.
There the electroweak coupling is derived from the Fermi constant and the gauge-boson masses,

.. math::

    \alpha_{G_\mu} = \frac{\sqrt{2}}{\pi} G_F M_W^2 \left(1 - \frac{M_W^2}{M_Z^2}\right) \, ,

and it does not run (it is a fixed coupling).

A |pineappl| grid only stores the powers of :math:`\alpha` for each of its orders, but not the
value of the coupling itself: the value used by the generator is already included in the weights
of the grid. Therefore *pineko* never uses :math:`\alpha_{G_\mu}` itself.

PDF evolution
-------------

The |QED| DGLAP evolution of the |PDF| in |eko| depends on the running coupling
:math:`\alpha(\mu^2)`, the solution of the |QED| renormalization group equation in the |MSbar|
scheme, with the quark and lepton thresholds.

*pineko* passes the theory-card value ``alphaqed`` to |eko| as the boundary condition
:math:`\alpha(Q_{\rm ref}^2)`, and sets the reference scale of the |QED| coupling equal to ``Qref``,
so that |eko| runs :math:`\alpha(\mu^2)` together with :math:`\alpha_s(\mu^2)`.

For this reason ``alphaqed`` must be the running |MSbar| coupling at ``Qref``, e.g. for
``Qref`` :math:`= M_Z` the five-flavour value :math:`\alpha^{(5)}(M_Z^2)` quoted by the Particle
Data Group. It must not be the fixed :math:`\alpha_{G_\mu}` of the hard cross sections, which is a
few percent smaller and does not obey the |QED| renormalization group equation.
