from __future__ import annotations

import asyncio
import concurrent.futures
from collections.abc import Callable
from functools import partial
from typing import Any, TypeVar

T = TypeVar("T")

# PyTorch/CUDA and Hugging Face datasets (pyarrow) must stay on one worker thread.
# Using asyncio's default thread pool caused native access violations on Windows
# when ImageNet HF streaming ran on a different thread than model loading.
_AI_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=1,
    thread_name_prefix="autolabel-ai",
)


async def run_in_ai_thread(func: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    loop = asyncio.get_running_loop()
    if kwargs:
        bound: Callable[[], T] = partial(func, *args, **kwargs)
    elif args:
        bound = partial(func, *args)
    else:
        bound = func
    return await loop.run_in_executor(_AI_EXECUTOR, bound)
