"""Local MCP Evidence Gateway for the exercise, served from a pre-built ``world.json``.

The world file holds entity data only (orders, payments, shipments, ...); it carries no labels
or expected answers. Every call is written to ``mock-data/audit.jsonl``; ``day24 package``
ships the audit records of the cited refs so the grader can check provenance.
"""

MOCK_REF_PREFIX = "ev_MOCK_"
