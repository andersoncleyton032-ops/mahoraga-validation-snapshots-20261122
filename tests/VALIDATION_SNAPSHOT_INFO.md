# Validation snapshot manifest — 29/11/2026

This branch exists to trigger the public snapshot workflow on the corrected current ValidationRunner blobs.

Private source commit: `af3ca2d83d9b31fd2f958b0e9f60f35ea530400e`
- `scripts/validate_project.py`: `6db8b319d4798c497dd725ae8371b3a220f653d1`
- `tests/test_validation_runner.py`: `8f757445125b89bfce3db2d0096ed20e2701e7cc`
- `.gitignore`: `06c344ff9e52f266d4adbcee9b91b3d66bde8dd5`

The snapshot also includes exact VisualDocumentLab source/tests from public validation PR #54 and the previously exact Blender governance files from PR #71. The public CI workflow runs all included tests and the four-file headless visual slice on Python 3.12 and 3.14.

This is validation-only. Do not merge. It does not run the private full-core profile or real device/Blender execution.
