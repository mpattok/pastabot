import logging

from app import App


def main() -> None:
    app = App('builtin-cogs', 'custom-cogs')
    app.run()


if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    logging.getLogger('discord').setLevel(logging.DEBUG)
    main()
