# Keep operator documentation concise

Carry the lessons from [cleanup](../done/0007-cleanup.md) into
[AGENTS.md](../../AGENTS.md) on [PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Cover short, shared procedures, safe defaults, readiness checks and
      OpenTofu verification. Include offline checks and drift detection.
- [x] Reflect the documentation-only CI exception and distinguish the
      installed Trust and Backup unlock paths from the planned adapters.
- [x] Check the guidance against the runbooks and security decisions,
      verify links, run local CI and stage for review.

The [writing guidance](../../AGENTS.md#writing-installation-guides-and-runbooks)
matches the documented sequence for all four OpenTofu roots. The GitHub
Actions exception covers documentation-only pushes. Local checks still
apply.

`CI_MOCK_SWAP=1 make ci` passed all 499 tests. Markdown links, shell
examples and Make targets passed offline checks. No live operations ran.
