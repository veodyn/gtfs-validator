from __future__ import annotations

from gtfs_validator.notices import Notice, Severity

UNIVOCITY_EXCEPTION_PREFIX = "com.univocity.parsers.common.TextParsingException - "
UNESCAPED_QUOTE_MESSAGE = (
    UNIVOCITY_EXCEPTION_PREFIX + "Unescaped quote character '\"' inside quoted value of CSV "
    "field. To allow unescaped quotes, set 'parseUnescapedQuotes' to 'true' in the CSV parser "
    "settings. Cannot parse CSV input."
)


def unexpected_character_message(character: str) -> str:
    return (
        UNIVOCITY_EXCEPTION_PREFIX + f"Unexpected character '{character}' following quoted "
        "value of CSV field. Expecting ','. Cannot parse CSV input."
    )


def column_too_long_message(cap: int) -> str:
    return (
        f"Length of parsed input ({cap + 1}) exceeds the maximum number of "
        f"characters defined in your parser settings ({cap})."
    )


class ParseFailure(Exception):
    def __init__(
        self, char_index: int, column_index: int, line_index: int, content: str, message: str
    ) -> None:
        super().__init__(message)
        self.char_index = char_index
        self.column_index = column_index
        self.line_index = line_index
        self.content = content
        self.message = message

    def notice(self, filename: str) -> Notice:
        return Notice(
            "csv_parsing_failed",
            Severity.ERROR,
            {
                "filename": filename,
                "charIndex": self.char_index,
                "columnIndex": self.column_index,
                "lineIndex": self.line_index,
                "message": self.message,
                "parsedContent": self.content,
            },
        )


class ColumnTooLong(ParseFailure):
    def __init__(
        self, char_index: int, column_index: int, line_index: int, content: str, cap: int
    ) -> None:
        super().__init__(
            char_index, column_index, line_index, content, column_too_long_message(cap)
        )


class UnescapedQuote(ParseFailure):
    pass
