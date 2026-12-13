"""Production extraction boundary.

Modules here, and the packages they are allowed to use (catalog, schema,
parsing, ingestion, validation, cost, config), must not import
``contractiq.gold`` or ``contractiq.evaluation``. Gold labels stay on the
evaluation side of that line. This package does not open the sealed test split.
"""
