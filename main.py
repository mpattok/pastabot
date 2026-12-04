import logging

from app import App

DEBUG = False

def main() -> None:
    app = App('builtin-cogs', 'custom-cogs')
    app.run()


if __name__ == '__main__':
    if DEBUG:
        logging.basicConfig(level=logging.DEBUG)
        logging.getLogger('discord').setLevel(logging.DEBUG)
    main()
