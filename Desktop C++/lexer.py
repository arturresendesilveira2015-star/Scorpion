import os
import re
from dataclasses import dataclass

@dataclass
class Token:
    type: str
    value: str
    line: int
    file: str = "main.scp"

TOKEN_SPECS = [
    ('COMMENT_MULTI', r'/\*[\s\S]*?\*/'),
    ('COMMENT_SINGLE', r'//.*'),
    ('NEWLINE', r'\n'),
    ('SKIP', r'[ \t\r]+'),
    ('FUNC_TYPE', r'[a-zA-Z0-9_]+_func\b'),
    ('KEYWORD', r'\b(head|body|end|if|elif|else|while|for|return|class|import|from|define|list|all|cpp|asm)\b'),
    ('TYPE', r'\b(int4|uint4|int8|uint8|int16|uint16|int32|uint32|int64|uint64|float|double|quad|decimal|doubleDecimal|bool|String|char)\b'),
    ('BOOL', r'\b(true|false)\b'),
    ('STRING', r'"(?:\\.|[^"\\])*"'),
    ('NUMBER', r'\b(?:0[xX][0-9a-fA-F]+|0[bB][01]+|\d+(?:\.\d+)?)\b'),
    ('ID', r'[a-zA-Z_][a-zA-Z0-9_]*'),
    ('OP', r'<<=|>>=|<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^=|==|!=|<=|>=|&&|\|\||\+\+|--|[=+\-*/%<>!&|^~]'),
    ('PUNCT', r'[:;,\.\(\)\[\]]'),
]

MASTER_REGEX = re.compile('|'.join(f'(?P<{name}>{pattern})' for name, pattern in TOKEN_SPECS))

def _format_lexer_error(file_name: str, line_num: int, source_lines: list[str], message: str, hint: str = None) -> str:
    header = f"Import error in '{file_name}' at line {line_num}, {message}"
    if not source_lines or line_num < 1 or line_num > len(source_lines):
        return f"{header}\n    Hint: {hint}\n" if hint else header

    lines_out = [header]
    start_idx = max(0, line_num - 2)
    end_idx = min(len(source_lines), line_num + 1)

    for idx in range(start_idx, end_idx):
        curr_ln = idx + 1
        prefix = "  > " if curr_ln == line_num else "    "
        text = source_lines[idx]
        lines_out.append(f"{prefix}{curr_ln:3d} | {text}")

        if curr_ln == line_num:
            stripped = text.lstrip()
            indent_len = len(text) - len(stripped)
            pointer_len = max(1, len(stripped))
            lines_out.append(f"        | {' ' * indent_len}{'^' * pointer_len}")

    if hint:
        lines_out.append(f"    Hint: {hint}")

    return "\n".join(lines_out) + "\n"

def _raw_tokenize(code: str, filename: str) -> list[Token]:
    tokens = []
    line = 1
    for match in MASTER_REGEX.finditer(code):
        kind = match.lastgroup
        value = match.group()
        if kind == 'NEWLINE':
            line += value.count('\n')
        elif kind in ('SKIP', 'COMMENT_SINGLE', 'COMMENT_MULTI'):
            line += value.count('\n')
        else:
            tokens.append(Token(kind, value, line, filename))
    return tokens

def tokenize(
    code: str,
    main_file_path: str = "main.scp",
    _imported: set = None,
    _base_lib_dir: str = None,
    _errors: list = None
) -> tuple[list[Token], list[str]]:
    is_root = _imported is None
    if is_root:
        _imported = set()
        _errors = []
        abs_main = os.path.abspath(main_file_path)
        _imported.add(abs_main)
        _base_lib_dir = os.path.join(os.path.dirname(abs_main), "lib")

    file_name = os.path.basename(main_file_path)
    source_lines = code.splitlines()
    raw_tokens = _raw_tokenize(code, file_name)
    final_tokens = []
    i = 0

    while i < len(raw_tokens):
        tok = raw_tokens[i]

        if tok.value == 'import':
            if i + 1 >= len(raw_tokens) or raw_tokens[i + 1].type != 'ID':
                err = _format_lexer_error(
                    file_name, tok.line, source_lines,
                    "expected module name after 'import'",
                    hint="Example: 'import motor;' or 'import motor from sensores;'."
                )
                if err not in _errors:
                    _errors.append(err)
                i += 1
                continue

            module_name = raw_tokens[i + 1].value
            source_folder = None
            step = 2

            if i + 2 < len(raw_tokens) and raw_tokens[i + 2].value == 'from':
                if i + 3 >= len(raw_tokens) or raw_tokens[i + 3].type != 'ID':
                    err = _format_lexer_error(
                        file_name, tok.line, source_lines,
                        "expected folder name after 'from'",
                        hint=f"Example: 'import {module_name} from my_folder;'."
                    )
                    if err not in _errors:
                        _errors.append(err)
                    i += 3
                    continue
                source_folder = raw_tokens[i + 3].value
                step = 4

            if i + step < len(raw_tokens) and raw_tokens[i + step].value == ';':
                step += 1

            if source_folder:
                target_path = os.path.join(_base_lib_dir, source_folder, f"{module_name}.scp")
                expected_hint = f"Make sure '{module_name}.scp' exists inside 'lib/{source_folder}/'."
            else:
                target_path = os.path.join(_base_lib_dir, f"{module_name}.scp")
                expected_hint = f"Make sure '{module_name}.scp' exists inside the 'lib/' folder next to your main file."

            abs_target = os.path.abspath(target_path)

            if not os.path.exists(abs_target):
                err = _format_lexer_error(
                    file_name, tok.line, source_lines,
                    "Imported file not founded",
                    hint=expected_hint
                )
                if err not in _errors:
                    _errors.append(err)
            elif abs_target not in _imported:
                _imported.add(abs_target)
                with open(abs_target, "r", encoding="utf-8") as lib_file:
                    lib_code = lib_file.read()

                lib_tokens, _ = tokenize(
                    lib_code,
                    main_file_path=abs_target,
                    _imported=_imported,
                    _base_lib_dir=_base_lib_dir,
                    _errors=_errors
                )
                final_tokens.extend(lib_tokens)

            i += step
        else:
            final_tokens.append(tok)
            i += 1

    if is_root:
        last_line = final_tokens[-1].line if final_tokens else 1
        final_tokens.append(Token('EOF', '', last_line, file_name))

    if _errors == []:
        print(f"Lexer INFO: {len(final_tokens)} tokens generated from '{file_name}'.")
        print(f"Lexer INFO: tokenized with no issues.")
    return final_tokens, _errors
