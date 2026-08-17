# Dependency reproducibility

`requirements.txt` pins every direct Python dependency and constrains it with
`constraints.txt`. The SAM repositories use immutable upstream Git commit
SHAs. The packaged runtime versions were verified together under Python 3.12
with `pip check`; the SAM SHAs were resolved directly from the upstream main
branches when this file was created.

`transformers==5.5.0` is paired with `huggingface_hub==1.27.0`. Transformers
5.5.0 is the first stable release containing fixes for the audited advisories,
and Hugging Face Hub 1.27.0 satisfies its `>=1.5.0,<2.0` requirement. Florence-2
and CLIP public imports remain compatible with this pair.

The Windows CUDA 12.6 audit environment uses `torch==2.13.0+cu126`,
`torchvision==0.28.0+cu126`, `pip==26.2.1`, and `setuptools==84.0.0`.
PyTorch 2.13 removes the setuptools upper bound present in PyTorch 2.12, which
allows the environment to use the audited setuptools release.

PyTorch, torchvision, and Triton are deliberately excluded from the constraints
file because the runtime build selects CPU, CUDA, and Windows-specific wheels
from different indexes. Build scripts install the appropriate PyTorch variant
first, then install `requirements.txt`, which consumes the shared constraints.

This is a pragmatic direct-dependency lock, not a cross-platform transitive
wheel lock. To refresh it:

1. Create clean CPU and CUDA Python 3.12 environments.
2. Resolve candidate stable versions and immutable SAM commits.
3. Upgrade pip and setuptools, then install the platform-specific PyTorch
   packages.
4. Install `requirements-dev.txt` and run `python -m pip check`.
5. Run the backend and Flutter test suites, then run `python -m pip_audit`.
6. Update both requirement files and `constraints.txt` in the same change.

Do not replace SAM commit SHAs with branches or tags. Do not add PyTorch-family
packages to the shared constraints file.
