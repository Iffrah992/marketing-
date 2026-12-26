import sys

from app.server import main

if __name__ == "__main__":
    main(open_browser="--no-browser" not in sys.argv)
