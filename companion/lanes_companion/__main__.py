"""`python -m lanes_companion`, and the entry the frozen desktop-app build starts from."""
import sys

from lanes_companion.cli import main

if __name__ == "__main__":
    sys.exit(main())
