from __future__ import annotations

from dataclasses import dataclass

from gtfs_validator.javaio import JavaStreamError
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.univocityappender import separator_note

UNIVOCITY_EXCEPTION_PREFIX = "com.univocity.parsers.common.TextParsingException - "
UNESCAPED_QUOTE_HEADLINE = (
    "Unescaped quote character '\"' inside quoted value of CSV field. To allow unescaped "
    "quotes, set 'parseUnescapedQuotes' to 'true' in the CSV parser settings. Cannot parse "
    "CSV input."
)
UNESCAPED_QUOTE_MESSAGE = UNIVOCITY_EXCEPTION_PREFIX + UNESCAPED_QUOTE_HEADLINE
INTERNAL_STATE = "Internal state when error was thrown: "
SETTINGS_BEFORE_CAP = (
    "Auto configuration enabled=true",
    "Auto-closing enabled=true",
    "Autodetect column delimiter=false",
    "Autodetect quotes=false",
    "Column reordering enabled=true",
    "Delimiters for detection=null",
    "Empty value=null",
    "Escape unquoted values=false",
    "Header extraction enabled=true",
    "Headers=null",
    "Ignore leading whitespaces=true",
    "Ignore leading whitespaces in quotes=false",
    "Ignore trailing whitespaces=true",
    "Ignore trailing whitespaces in quotes=false",
    "Input buffer size=1048576",
    "Input reading on separate thread=false",
    "Keep escape sequences=false",
    "Keep quotes=false",
    "Length of content displayed on error=-1",
    "Line separator detection enabled=false",
)
SETTINGS_AFTER_CAP = (
    "Maximum number of columns=512",
    "Normalize escaped line separators=true",
    "Null value=null",
    "Number of records to read=all",
    "Processor=none",
    "Restricting data in exceptions=false",
    "RowProcessor error handler=null",
    "Selected fields=none",
    "Skip bits as whitespace=true",
    "Skip empty lines=true",
    "Unescaped quote handling=RAISE_ERROR",
)
FORMAT_SETTINGS = (
    "Comment character=#",
    "Field delimiter=,",
    "Line separator (normalized)=\\n",
    "Line separator sequence=\\n",
    'Quote character="',
    'Quote escape character="',
    "Quote escape escape character=null",
)
LINE_SEPARATOR_CHARACTERS = ("\n", "\r")


def unexpected_character_message(character: str) -> str:
    return UNIVOCITY_EXCEPTION_PREFIX + unexpected_character_headline(character)


def unexpected_character_headline(character: str) -> str:
    return (
        f"Unexpected character '{character}' following quoted value of CSV field. "
        "Expecting ','. Cannot parse CSV input."
    )


def column_too_long_message(cap: int) -> str:
    return (
        f"Length of parsed input ({cap + 1}) exceeds the maximum number of "
        f"characters defined in your parser settings ({cap})."
    )


def parser_configuration(cap: int) -> str:
    settings = (*SETTINGS_BEFORE_CAP, f"Maximum number of characters per column={cap}")
    settings = (*settings, *SETTINGS_AFTER_CAP)
    return (
        "Parser Configuration: CsvParserSettings:\n"
        + "\n".join("\t" + setting for setting in settings)
        + "Format configuration:\n\tCsvFormat:\n"
        + "\n".join("\t\t" + setting for setting in FORMAT_SETTINGS)
    )


@dataclass(frozen=True)
class ParserState:
    records_before: int
    headers: list[str] | None
    cap: int


class ParseFailure(Exception):
    wrapped = False

    def __init__(
        self, char_index: int, column_index: int, line_index: int, content: str, headline: str
    ) -> None:
        super().__init__(headline)
        self.char_index = char_index
        self.column_index = column_index
        self.line_index = line_index
        self.content = content
        self.headline = headline

    @property
    def message(self) -> str:
        return UNIVOCITY_EXCEPTION_PREFIX + self.headline if self.wrapped else self.headline

    @property
    def stop_units(self) -> int | None:
        return self.char_index

    def full_message(self, state: ParserState) -> str:
        if any(separator in self.content for separator in LINE_SEPARATOR_CHARACTERS):
            return self.message
        internal = INTERNAL_STATE + self._state_text(state)
        configuration = parser_configuration(state.cap)
        if self.wrapped:
            return f"{self.message}\n{internal}\n{configuration}\n{internal}"
        return f"{self.headline} \n{configuration}\n{internal}"

    def _state_text(self, state: ParserState) -> str:
        headers = "" if state.headers is None else f", headers=[{', '.join(state.headers)}]"
        content = f", content parsed={self.content}" if self.content else ""
        return (
            f"line={self.line_index}, column={self.column_index}, "
            f"record={state.records_before}, charIndex={self.char_index}{headers}{content}"
        )

    def notice(self, filename: str, state: ParserState | None = None) -> Notice:
        return Notice(
            "csv_parsing_failed",
            Severity.ERROR,
            {
                "filename": filename,
                "charIndex": self.char_index,
                "columnIndex": self.column_index,
                "lineIndex": self.line_index,
                "message": self.message if state is None else self.full_message(state),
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
    wrapped = True


READ_FAILURE_PREFIX = "java.lang.IllegalStateException - Error reading from input"
NO_MESSAGE = "Error parsing input: "
NULL_CHARACTERS_NOTE = (
    "\nIdentified {count} null characters ('\0') on parsed content. This may indicate the data "
    "is corrupt or its encoding is invalid. Parsed content:\n\tParsed content: {content}"
)


class ReadFailure(ParseFailure):
    def __init__(
        self,
        char_index: int,
        column_index: int,
        line_index: int,
        content: str,
        appender: str,
        failure: JavaStreamError,
    ) -> None:
        if failure.is_io:
            headline = READ_FAILURE_PREFIX
        else:
            reason = "null" if failure.java_message is None else failure.java_message
            headline = f"{failure.java_class} - {reason}"
        super().__init__(char_index, column_index, line_index, content, headline)
        self.appender = appender

    @property
    def stop_units(self) -> int | None:
        return None

    def full_message(self, state: ParserState) -> str:
        message = self.headline + separator_note(self.appender)
        if "\0" in self.content:
            message += NULL_CHARACTERS_NOTE.format(
                count=self.content.count("\0"), content=self.content.replace("\0", "\\0")
            )
        details = [
            f"line={self.line_index}",
            f"column={self.column_index}",
            f"record={state.records_before}",
        ]
        if self.char_index:
            details.append(f"charIndex={self.char_index}")
        if state.headers is not None:
            details.append(f"headers=[{', '.join(state.headers)}]")
        if self.content:
            details.append(f"content parsed={self.content}")
        return f"{message}\n{parser_configuration(state.cap)}\n{INTERNAL_STATE}{', '.join(details)}"


def unreadable_head_notice(filename: str, message: str | None) -> Notice:
    return Notice(
        "csv_parsing_failed",
        Severity.ERROR,
        {
            "filename": filename,
            "charIndex": 0,
            "columnIndex": -1,
            "lineIndex": -1,
            "message": NO_MESSAGE if message is None else message,
            "parsedContent": "",
        },
    )
