"""Analysis pipeline: face geometry, regions, metrics, quality, and calibration.

Import submodules directly (`from app.analysis.pipeline import analyze`). This file
stays free of re-exports on purpose: `pipeline` imports its sibling modules, so
re-exporting it here would create an import cycle through the package.
"""
