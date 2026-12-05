import torch

from backend.ai.loaders.florence import create_florence_handle


def test_cpu_florence_ignores_float16() -> None:
    handle = create_florence_handle("florence-2-base", "cpu", "float16")
    assert handle.dtype == torch.float32


def test_cuda_florence_keeps_float16() -> None:
    handle = create_florence_handle("florence-2-base", "cuda", "float16")
    assert handle.dtype == torch.float16
