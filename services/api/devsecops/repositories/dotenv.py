import re

from ..errors import Problem

MAX_BYTES = 65_536
ENTRY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]{0,127})\s*=\s*(.*)$")


def _read_quoted(lines: list[str], start: int, first: str) -> tuple[str, int]:
    quote = first[0]
    chars: list[str] = []
    pair = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
    for index in range(start, len(lines)):
        part = first[1:] if index == start else lines[index]
        cursor = 0
        while cursor < len(part):
            char = part[cursor]
            if char == quote:
                trailing = part[cursor + 1:].strip()
                if trailing and not trailing.startswith("#"):
                    raise Problem(422, "invalid_dotenv", f"Unexpected text after a quoted value on line {index + 1}.")
                return "".join(chars), index
            if quote == '"' and char == "\\" and cursor + 1 < len(part):
                cursor += 1
                chars.append(pair.get(part[cursor], "\\" + part[cursor]))
            else:
                chars.append(char)
            cursor += 1
        chars.append("\n")
    raise Problem(422, "invalid_dotenv", f"Unclosed quoted value starting on line {start + 1}.")


def parse_dotenv(raw: bytes) -> dict[str, str]:
    if len(raw) > MAX_BYTES:
        raise Problem(422, "dotenv_too_large", "Use a dotenv input of at most 64 KiB.")
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError as exc:
        raise Problem(422, "invalid_dotenv_encoding", "The dotenv input must use UTF-8.") from exc
    items = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        match = ENTRY.fullmatch(line)
        if match is None:
            raise Problem(422, "invalid_dotenv", f"Expected NAME=value on line {index + 1}.")
        name, text = match.groups()
        if name in items:
            raise Problem(422, "dotenv_duplicate", f"{name} is repeated on line {index + 1}.")
        if text.startswith(("'", '"')):
            value, index = _read_quoted(lines, index, text)
        else:
            value = "" if text.startswith("#") else re.split(r"\s+#", text, maxsplit=1)[0].rstrip()
        if len(value.encode()) > 12_288 or "\x00" in value:
            raise Problem(422, "dotenv_value_invalid", f"The value for {name} is invalid or too large.")
        if len(items) >= 80:
            raise Problem(422, "dotenv_too_many_variables", "Import at most 80 variables at once.")
        items[name] = value
        index += 1
    if not items:
        raise Problem(422, "dotenv_empty", "Enter at least one dotenv variable.")
    return items
