"""Back-office features copied from sf_trading (Steel Force trading's app), which is NOT installed on this site.

The tree mirrors sf_trading/sf_trading/ (sf_trading.X is steelforce_custom.backoffice.X here) so a later sf_trading fix
can be compared and carried over file by file. Only what steelforce_custom/hooks.py registers runs.
"""

from steelforce_custom import __version__  # noqa: F401  (code that reads the app version)
