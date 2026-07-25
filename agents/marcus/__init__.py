"""Marcus — claims triage agent (Phase 1 demo)."""

# Keep this package lightweight so `python -m agents.marcus.runner` doesn't
# pre-import the runner module (avoids runpy RuntimeWarning).

__all__ = ["run_marcus", "MarcusInput"]


def __getattr__(name: str):
    if name in {"run_marcus", "MarcusInput"}:
        from .runner import MarcusInput, run_marcus

        return run_marcus if name == "run_marcus" else MarcusInput
    raise AttributeError(name)
