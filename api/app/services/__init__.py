"""Application services: orchestration that routers delegate to.

Import submodules directly (`from app.services import scan_service`). Kept free of
re-exports because the services import one another, and re-exporting them here would
make that a cycle through the package.
"""
