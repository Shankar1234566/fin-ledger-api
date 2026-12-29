"""Allow ``python -m src ...`` to behave like the ``fin-ledger`` script."""

from .cli import run

if __name__ == "__main__":
    run()
