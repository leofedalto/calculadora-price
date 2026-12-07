from __future__ import annotations

import sys

from src.cli import run


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("\nExecucao cancelada pelo usuario.")
        sys.exit(130)
    except Exception as exc:  # pragma: no cover - protecao da interface CLI
        print(f"\nErro: {exc}")
        sys.exit(1)
