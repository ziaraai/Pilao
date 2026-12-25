"""What a process loads once, before it is asked anything (ADR-089)."""

import gc

from app.ai import llm


def settle() -> None:
    """The AI library, loaded now rather than by the first question. Then all that is loaded is
    set aside for good: otherwise Python looks through it again each time it frees memory, half
    a second during which nobody is answered."""
    llm.warm_up()
    gc.collect()
    gc.freeze()
