"""Parser failures. They are not the same thing as an absent field."""


class ParserError(Exception):
    """The file could not be read as a PDF by this parser."""
