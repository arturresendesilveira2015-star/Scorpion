import json
from lexer import Token, tokenize

class ASTBuilder:
    def __init__(self, tokens: list[Token], source_code: str = ""):
        self.tokens = tokens
        self.source_lines = source_code.splitlines()
        self.pos = 0
        self.section = "Environment"
        self.all_symbols = {}
        self.errors = []

    def current(self) -> Token:
        return self.tokens[self.pos]

    def is_var_type(self, tok: Token) -> bool:
        if tok.type == 'TYPE' or tok.value in ('list', 'all'):
            return True
        if tok.type == 'ID' and self.all_symbols.get(tok.value, (None, None))[0] == 'class':
            return True
        return False

    def format_snippet(self, line_num: int, hint: str = None) -> str:
        if not self.source_lines or line_num < 1 or line_num > len(self.source_lines):
            return f"    Hint: {hint}\n" if hint else ""

        lines_out = []
        start_idx = max(0, line_num - 2)
        end_idx = min(len(self.source_lines), line_num + 1)

        for idx in range(start_idx, end_idx):
            curr_ln = idx + 1
            prefix = "  > " if curr_ln == line_num else "    "
            text = self.source_lines[idx]
            lines_out.append(f"{prefix}{curr_ln:3d} | {text}")

            if curr_ln == line_num:
                stripped = text.lstrip()
                indent_len = len(text) - len(stripped)
                pointer_len = max(1, len(stripped))
                lines_out.append(f"        | {' ' * indent_len}{'^' * pointer_len}")

        if hint:
            lines_out.append(f"    Hint: {hint}")

        return "\n".join(lines_out) + "\n"

    def add_error(self, message: str, line: int = None, section: str = None, hint: str = None):
        err_line = line if line is not None else self.current().line
        err_sec = section if section is not None else self.section
        header = f"{err_sec} error at line {err_line}, {message}"
        snippet = self.format_snippet(err_line, hint)
        full_msg = f"{header}\n{snippet}" if snippet else header
        if full_msg not in self.errors:
            self.errors.append(full_msg)

    def add_declaration_error(self, line1: int, line2: int, message: str, hint: str = None):
        header = f"Declaration error at lines {line1} and {line2}, {message}"
        snippet = self.format_snippet(line2, hint)
        full_msg = f"{header}\n{snippet}" if snippet else header
        if full_msg not in self.errors:
            self.errors.append(full_msg)

    def synchronize(self, stop_tokens=(';', 'end', 'head', 'body', 'class')):
        while self.current().type != 'EOF':
            if self.current().value in stop_tokens or self.current().type == 'FUNC_TYPE':
                if self.current().value == ';':
                    self.pos += 1
                return
            self.pos += 1

    def register_symbol(self, name: str, kind: str, line: int):
        if name in self.all_symbols:
            prev_kind, prev_line = self.all_symbols[name]
            if prev_kind == kind:
                plural = {
                    "variable": "variables",
                    "function": "functions",
                    "class": "classes",
                    "define": "defines"
                }.get(kind, "identifiers")
                msg = f"{plural} can't be the same name ('{name}')"
                hint = f"Rename '{name}' here or at line {prev_line} so each {kind} has a unique name."
            else:
                msg = f"'{name}' was already declared as a {prev_kind} and can't be declared again as a {kind}"
                hint = f"Choose a different name for this {kind} to avoid conflicting with the {prev_kind} at line {prev_line}."
            self.add_declaration_error(prev_line, line, msg, hint)
        else:
            self.all_symbols[name] = (kind, line)

    def consume(self, expected_type: str = None, expected_val: str = None, custom_msg: str = None, hint: str = None) -> Token | None:
        tok = self.current()
        if expected_type and tok.type != expected_type:
            msg = custom_msg or f"expected {expected_type}, but found '{tok.value}'"
            self.add_error(msg, tok.line, hint=hint)
            return None
        if expected_val and tok.value != expected_val:
            msg = custom_msg or f"expected '{expected_val}', but found '{tok.value}'"
            self.add_error(msg, tok.line, hint=hint)
            return None
        self.pos += 1
        return tok
    def build(self) -> tuple[dict, list[str]]:
        ast = {
            "environment": {
                "defines": [],
                "native": [],
                "classes": [],
                "functions": []
            },
            "head": [],
            "body": []
        }

        last_pos = -1
        while self.current().type != 'EOF':
            if self.pos == last_pos:
                self.pos += 1
                continue
            last_pos = self.pos

            self.section = "Environment"
            tok = self.current()

            if tok.value == 'define':
                res = self.parse_define()
                if res:
                    ast["environment"]["defines"].append(res)
            elif tok.value in ('cpp', 'asm'):
                native = self.parse_inline_native()
                if native:
                    ast["environment"]["native"].append(native)
            elif tok.value == 'class':
                res = self.parse_class()
                if res:
                    ast["environment"]["classes"].append(res)
            elif tok.type == 'FUNC_TYPE':
                res = self.parse_function()
                if res:
                    ast["environment"]["functions"].append(res)
            elif tok.value == 'head':
                start_line = tok.line
                self.consume('KEYWORD', 'head')
                if not self.consume('PUNCT', ':', "expected ':' after 'head'", hint="Start the block using 'head:'."):
                    self.synchronize()
                    continue
                self.section = "Head"
                ast["head"] = self.parse_block("head", start_line)
                if self.consume('KEYWORD', 'end', f"head started at line {start_line} was not finished", hint="Close the head block with 'end;'."):
                    self.consume('PUNCT', ';', "expected ';' after 'end' in head", hint="Add ';' right after 'end' -> 'end;'.")
                elif self.current().type != 'EOF':
                    self.pos += 1
            elif tok.value == 'body':
                start_line = tok.line
                self.consume('KEYWORD', 'body')
                if not self.consume('PUNCT', ':', "expected ':' after 'body'", hint="Start the block using 'body:'."):
                    self.synchronize()
                    continue
                self.section = "Body"
                ast["body"] = self.parse_block("body", start_line)
                if self.consume('KEYWORD', 'end', f"body started at line {start_line} was not finished", hint="Close the body block with 'end;'."):
                    self.consume('PUNCT', ';', "expected ';' after 'end' in body", hint="Add ';' right after 'end' -> 'end;'.")
                elif self.current().type != 'EOF':
                    self.pos += 1
            elif self.is_var_type(tok):
                self.add_error(
                    "variables can't be declared at environment",
                    tok.line,
                    hint="Move this variable declaration inside 'head:' (for global state) or inside a function/'body:'."
                )
                self.synchronize((';',))
            else:
                self.add_error(
                    f"unexpected '{tok.value}' at environment",
                    tok.line,
                    hint="Only 'import', 'define', 'class', 'cpp', 'asm', functions ('_func'), 'head:' and 'body:' are allowed here."
                )
                self.pos += 1

        return ast, self.errors

    def parse_define(self) -> dict | None:
        self.consume('KEYWORD', 'define')
        name_tok = self.consume('ID', custom_msg="expected constant name after 'define'", hint="Example: 'define LED_PIN 6'.")
        if not name_tok:
            self.synchronize((';',))
            return None
        self.register_symbol(name_tok.value, "define", name_tok.line)
        start_line = self.current().line
        val_parts = []
        while self.current().type != 'EOF' and self.current().line == start_line and self.current().value != ';':
            val_parts.append(self.consume().value)
        if not val_parts:
            self.add_error(f"define '{name_tok.value}' is missing a value", start_line, hint=f"Assign a value on the same line, e.g.: 'define {name_tok.value} 10'.")
        if self.current().value == ';':
            self.consume('PUNCT', ';')
        return {"define": {"name": name_tok.value, "value": " ".join(val_parts)}}
    def parse_class(self) -> dict | None:
        outer = self.all_symbols
        self.all_symbols = {k: v for k, v in outer.items() if v[0] in ('class', 'define')}
        name = self.tokens[self.pos + 1].value
        if name in outer:
            self.all_symbols[name] = outer[name]
        node = self._parse_class()
        if name in self.all_symbols:
            outer[name] = self.all_symbols[name]
        self.all_symbols = outer
        return node

    def _parse_class(self) -> dict | None:
        start_line = self.current().line
        self.consume('KEYWORD', 'class')
        name_tok = self.consume('ID', custom_msg="expected class name", hint="Example: 'class Sensor:'.")
        if not name_tok:
            self.synchronize(('end',))
            return None
        self.register_symbol(name_tok.value, "class", name_tok.line)
        if not self.consume('PUNCT', ':', f"expected ':' after class '{name_tok.value}'", hint=f"Use 'class {name_tok.value}:' to open the class block."):
            self.synchronize(('end',))
            return None

        prev_section = self.section
        self.section = f"Class '{name_tok.value}'"
        attributes = []
        methods = []

        while self.current().type != 'EOF' and self.current().value != 'end':
            tok = self.current()
            if tok.type == 'FUNC_TYPE':
                fn = self.parse_function()
                if fn:
                    methods.append(fn)
            elif self.is_var_type(tok):
                var = self.parse_var_decl()
                if var:
                    attributes.append(var)
            elif tok.value in ('cpp', 'asm'):
                native = self.parse_inline_native()
                if native:
                    attributes.append(native)
            elif tok.value in ('class', 'import', 'define'):
                self.add_error(f"{tok.value}s can only be declared at environment", tok.line, hint=f"Move this '{tok.value}' outside the class into the top environment.")
                self.synchronize((';', 'end'))
            else:
                self.add_error(f"invalid statement '{tok.value}' inside class '{name_tok.value}'", tok.line, hint="Classes can only contain variable attributes, '_func' methods, and 'cpp'/'asm'.")
                self.pos += 1

        if self.current().type == 'EOF':
            self.add_error(f"class '{name_tok.value}' started at line {start_line} was not finished", start_line, hint="Close the class block with 'end;'.")
        else:
            self.consume('KEYWORD', 'end')
            self.consume('PUNCT', ';', f"expected ';' after 'end' of class '{name_tok.value}'", hint="Always close 'end' with a semicolon: 'end;'.")

        self.section = prev_section
        return {"class": {"name": name_tok.value, "attributes": attributes, "methods": methods}}

    def parse_function(self) -> dict | None:
        outer = self.all_symbols
        self.all_symbols = {k: v for k, v in outer.items() if v[0] != 'variable'}
        node = self._parse_function()
        outer.update({k: v for k, v in self.all_symbols.items() if v[0] != 'variable'})
        self.all_symbols = outer
        return node

    def _parse_function(self) -> dict | None:
        start_line = self.current().line
        func_tok = self.consume('FUNC_TYPE')
        ret_type = func_tok.value[:-5]
        list_size = None
        list_element_type = None
        if func_tok.value == 'list_func':
            if not self.consume('PUNCT', '[', "expected '[' after 'list_func'", hint="Syntax: 'list_func[size, type] myFunction():'."):
                self.synchronize(('end',))
                return None
            list_size, ok = self.collect_until(',', "expected ',' separating size and type in 'list_func'", hint="Syntax: 'list_func[10, int8] myFunction():'.")
            if not ok:
                return None
            self.consume('PUNCT', ',')
            elem_tok = self.consume(custom_msg="expected element type in 'list_func'", hint="Specify a valid type like 'int8', 'float' or 'String'.")
            if not elem_tok:
                self.synchronize(('end',))
                return None
            list_element_type = elem_tok.value
            if not self.consume('PUNCT', ']', "expected ']' to close 'list_func'", hint="Close brackets with ']' before the function name."):
                self.synchronize(('end',))
                return None
        name_tok = self.consume('ID', custom_msg="expected function name", hint=f"Example: '{func_tok.value} myFunction():'.")
        if not name_tok:
            self.synchronize(('end',))
            return None
        self.register_symbol(name_tok.value, "function", name_tok.line)

        if not self.consume('PUNCT', '(', f"expected '(' after function '{name_tok.value}'", hint=f"Add parentheses after the name: '{name_tok.value}()'."):
            self.synchronize(('end',))
            return None
        params = self.parse_params(name_tok.value)
        self.consume('PUNCT', ')', f"expected ')' after parameters in function '{name_tok.value}'", hint="Close the parameter list with ')'.")
        if not self.consume('PUNCT', ':', f"expected ':' to start function '{name_tok.value}'", hint="Add ':' right after ')' to open the function body."):
            self.synchronize(('end',))
            return None

        prev_section = self.section
        self.section = f"Function '{name_tok.value}'"
        func_body = self.parse_block(f"function '{name_tok.value}'", start_line)

        end_return = None
        if self.current().type == 'EOF':
            self.add_error(f"function '{name_tok.value}' started at line {start_line} was not finished", start_line, hint="Close the function with 'end <return_value>;' or 'end;'.")
        else:
            self.consume('KEYWORD', 'end')
            if self.current().value != ';':
                end_return, ok = self.collect_until(';', f"function '{name_tok.value}' return value was not closed with ';'", hint="Add ';' after the return value, e.g.: 'end 0;'.")
                if ok:
                    self.consume('PUNCT', ';')
            else:
                self.consume('PUNCT', ';')

        self.section = prev_section
        return {
            "function": {
                "name": name_tok.value,
                "return_type": ret_type,
                "return_list_size": list_size,
                "return_list_element_type": list_element_type,
                "params": params,
                "body": func_body,
                "end_return": end_return
            }
        }

    def parse_params(self, func_name: str) -> list:
        params = []
        while self.current().type != 'EOF' and self.current().value != ')':
            if self.current().value == ',':
                self.consume('PUNCT', ',')
                continue
            if self.current().value == ':':
                break
            ptype = self.consume().value
            pname_tok = self.consume('ID', custom_msg=f"expected parameter name after type '{ptype}' in function '{func_name}'", hint=f"Example: '{ptype} value'.")
            if pname_tok:
                self.register_symbol(pname_tok.value, "variable", pname_tok.line)
                params.append({"type": ptype, "name": pname_tok.value})
            else:
                break
        return params

    def parse_block(self, block_name: str, block_start_line: int) -> list:
        statements = []
        last_pos = -1
        while self.current().type != 'EOF' and self.current().value not in ('end', 'elif', 'else'):
            if self.pos == last_pos:
                self.pos += 1
                continue
            last_pos = self.pos

            tok = self.current()

            if tok.type == 'FUNC_TYPE':
                self.add_error("functions can only be declared at environment", tok.line, hint="Move this function outside 'head:'/'body:' to the top level of the file.")
                self.synchronize(('end',))
                if self.current().value == 'end':
                    self.pos += 1
                    while self.current().type != 'EOF' and self.current().value != ';':
                        self.pos += 1
                    if self.current().value == ';':
                        self.pos += 1
            elif tok.value == 'class':
                self.add_error("classes can only be declared at environment", tok.line, hint="Move this class definition to the top level of the file.")
                self.synchronize(('end',))
                if self.current().value == 'end':
                    self.pos += 1
                    if self.current().value == ';':
                        self.pos += 1
            elif tok.value == 'import':
                self.add_error("imports can only be declared at environment", tok.line, hint="Move all 'import' statements to the top of the file.")
                self.synchronize((';',))
            elif tok.value == 'define':
                self.add_error("defines can only be declared at environment", tok.line, hint="Move all 'define' constants to the top of the file.")
                self.synchronize((';',))
            elif self.is_var_type(tok):
                var = self.parse_var_decl()
                if var:
                    statements.append(var)
            elif tok.value == 'if':
                statements.append(self.parse_if())
            elif tok.value == 'while':
                statements.append(self.parse_while())
            elif tok.value == 'for':
                statements.append(self.parse_for())
            elif tok.value == 'return':
                self.consume('KEYWORD', 'return')
                if self.consume('PUNCT', ';', "expected ';' after 'return'", hint="Use 'return;' without a value (Scorpion handles error returns automatically)."):
                    statements.append({"return": {}})
                else:
                    self.synchronize((';',))
            elif tok.value in ('cpp', 'asm'):
                native = self.parse_inline_native()
                if native:
                    statements.append(native)
            else:
                expr, ok = self.collect_until(';', f"missing ';' at the end of statement '{tok.value}'", hint="Every statement in Scorpion must end with ';'.")
                if ok:
                    self.consume('PUNCT', ';')
                    statements.append({"statement": {"expression": expr}})
                elif self.current().type != 'EOF' and self.current().value not in ('end', 'elif', 'else'):
                    self.pos += 1

        if self.current().type == 'EOF':
            self.add_error(f"{block_name} was not finished", block_start_line, hint=f"Add 'end;' to close '{block_name}'.")

        return statements
    def parse_var_decl(self) -> dict | None:
        tok = self.current()
        if tok.value == 'list':
            self.consume('KEYWORD', 'list')
            if not self.consume('PUNCT', '[', "expected '[' after 'list'", hint="Syntax: 'list[size, type] name;'."):
                self.synchronize((';',))
                return None
            size, ok1 = self.collect_until(',', "expected ',' separating size and type in 'list'", hint="Syntax: 'list[10, int8] my_list;'.")
            if not ok1:
                return None
            self.consume('PUNCT', ',')
            elem_tok = self.consume(custom_msg="expected element type in 'list'", hint="Specify a valid type like 'int8', 'float' or 'String'.")
            if not elem_tok:
                self.synchronize((';',))
                return None
            if not self.consume('PUNCT', ']', "expected ']' to close 'list' declaration", hint="Close brackets with ']' before the variable name."):
                self.synchronize((';',))
                return None
            name_tok = self.consume('ID', custom_msg="expected variable name after 'list'", hint="Provide a name for your list, e.g.: 'list[10, int8] items;'.")
            if not name_tok:
                self.synchronize((';',))
                return None
            self.register_symbol(name_tok.value, "variable", name_tok.line)
            val = None
            if self.current().value == '=':
                self.consume('OP', '=')
                val, ok2 = self.collect_until(';', f"missing ';' after list '{name_tok.value}' assignment", hint="End the assignment with ';'.")
                if not ok2:
                    return None
            if not self.consume('PUNCT', ';', f"missing ';' after list '{name_tok.value}' declaration", hint="Add ';' at the end of the declaration."):
                self.synchronize((';',))
                return None
            return {"var_decl": {"type": "list", "element_type": elem_tok.value, "size": size, "name": name_tok.value, "value": val}}
        else:
            vtype = self.consume().value
            name_tok = self.consume('ID', custom_msg=f"expected variable name after '{vtype}'", hint=f"Example: '{vtype} counter = 0;'.")
            if not name_tok:
                self.synchronize((';',))
                return None
            self.register_symbol(name_tok.value, "variable", name_tok.line)
            val = None
            if self.current().value == '=':
                self.consume('OP', '=')
                val, ok = self.collect_until(';', f"missing ';' after variable '{name_tok.value}' assignment", hint="Add ';' at the end of the line.")
                if not ok:
                    return None
            if not self.consume('PUNCT', ';', f"missing ';' after variable '{name_tok.value}' declaration", hint="Add ';' at the end of the declaration."):
                self.synchronize((';',))
                return None
            return {"var_decl": {"type": vtype, "name": name_tok.value, "value": val}}

    def parse_if(self) -> dict:
        start_line = self.current().line
        self.consume('KEYWORD', 'if')
        cond, ok = self.collect_until(':', "expected ':' after 'if' condition", hint="Example: 'if a < 10:'.")
        if ok:
            self.consume('PUNCT', ':')
        if_body = self.parse_block("if", start_line)

        elifs = []
        while self.current().value == 'elif':
            elif_line = self.current().line
            self.consume('KEYWORD', 'elif')
            e_cond, e_ok = self.collect_until(':', "expected ':' after 'elif' condition", hint="Example: 'elif a == 10:'.")
            if e_ok:
                self.consume('PUNCT', ':')
            e_body = self.parse_block("elif", elif_line)
            elifs.append({"condition": e_cond, "body": e_body})

        else_body = None
        if self.current().value == 'else':
            else_line = self.current().line
            self.consume('KEYWORD', 'else')
            self.consume('PUNCT', ':', "expected ':' after 'else'", hint="Use 'else:' with a colon.")
            else_body = self.parse_block("else", else_line)

        if self.current().type == 'EOF':
            self.add_error("if was not finished", start_line, hint="Close the 'if' block with 'end;'.")
        else:
            if self.consume('KEYWORD', 'end', "if was not finished", hint="Close the 'if' block with 'end;'."):
                self.consume('PUNCT', ';', "expected ';' after 'end' of if", hint="Add ';' after 'end' -> 'end;'.")
            elif self.current().type != 'EOF':
                self.pos += 1

        node = {"if": {"condition": cond, "body": if_body}}
        if elifs:
            node["elif"] = elifs
        if else_body is not None:
            node["else"] = {"body": else_body}
        return node

    def parse_while(self) -> dict:
        start_line = self.current().line
        self.consume('KEYWORD', 'while')
        cond, ok = self.collect_until(':', "expected ':' after 'while' condition", hint="Example: 'while x < 100:'.")
        if ok:
            self.consume('PUNCT', ':')
        w_body = self.parse_block("while", start_line)

        if self.current().type == 'EOF':
            self.add_error("while was not finished", start_line, hint="Close the 'while' loop with 'end;'.")
        else:
            if self.consume('KEYWORD', 'end', "while was not finished", hint="Close the 'while' loop with 'end;'."):
                self.consume('PUNCT', ';', "expected ';' after 'end' of while", hint="Add ';' after 'end' -> 'end;'.")
            elif self.current().type != 'EOF':
                self.pos += 1

        return {"while": {"condition": cond, "body": w_body}}

    def parse_for(self) -> dict:
        start_line = self.current().line
        self.consume('KEYWORD', 'for')
        self.consume('PUNCT', '(', "expected '(' after 'for'", hint="Example: 'for (int8 i = 0; i < 10; i++):'.")
        init, ok1 = self.collect_until(';', "expected ';' after 'for' initialization", hint="Separate 'for' parts with ';'.")
        if ok1:
            self.consume('PUNCT', ';')
        cond, ok2 = self.collect_until(';', "expected ';' after 'for' condition", hint="Separate 'for' parts with ';'.")
        if ok2:
            self.consume('PUNCT', ';')
        step, ok3 = self.collect_until(')', "expected ')' after 'for' increment", hint="Close 'for' header with ')'.")
        if ok3:
            self.consume('PUNCT', ')')
        self.consume('PUNCT', ':', "expected ':' to start 'for' block", hint="Add ':' after ')' to open the loop.")
        f_body = self.parse_block("for", start_line)

        if self.current().type == 'EOF':
            self.add_error("for was not finished", start_line, hint="Close the 'for' loop with 'end;'.")
        else:
            if self.consume('KEYWORD', 'end', "for was not finished", hint="Close the 'for' loop with 'end;'."):
                self.consume('PUNCT', ';', "expected ';' after 'end' of for", hint="Add ';' after 'end' -> 'end;'.")
            elif self.current().type != 'EOF':
                self.pos += 1

        return {"for": {"init": init, "condition": cond, "step": step, "body": f_body}}

    def parse_inline_native(self) -> dict | None:
        kind = self.consume('KEYWORD').value
        if not self.consume('PUNCT', '(', f"expected '(' after '{kind}'", hint=f"Syntax: '{kind}(\"native code\");'."):
            self.synchronize((';',))
            return None
        code_str = self.consume('STRING', custom_msg=f"expected string code inside '{kind}()'", hint=f"Wrap the native code in double quotes: '{kind}(\"...\");'.")
        if not code_str:
            self.synchronize((';',))
            return None
        self.consume('PUNCT', ')', f"expected ')' after '{kind}' code", hint="Close parentheses with ')'.")
        self.consume('PUNCT', ';', f"expected ';' after '{kind}()'", hint="End the statement with ';'.")
        return {kind: {"code": code_str.value[1:-1].replace('\\"', '"')}}

    def collect_until(self, stop_val: str, error_msg: str, hint: str = None) -> tuple[str, bool]:
        start_line = self.current().line
        parts = []
        depth = 0
        while self.current().type != 'EOF':
            val = self.current().value
            if val in ('(', '['):
                depth += 1
            elif val in (')', ']'):
                if depth == 0 and val == stop_val:
                    return " ".join(parts), True
                depth -= 1
            elif depth == 0 and val == stop_val:
                return " ".join(parts), True
            elif depth == 0 and val in ('end', 'head', 'body') and stop_val in (';', ':'):
                self.add_error(error_msg, start_line, hint=hint)
                return " ".join(parts), False
            parts.append(self.consume().value)

        self.add_error(error_msg, start_line, hint=hint)
        return " ".join(parts), False

if __name__ == "__main__":
    codigo_teste = """
    cpp("#include <LovyanGFX.hpp>");
    cpp("static LGFX tft;");

    head:
        cpp("tft.init();");
    end;
    """
    tokens, lex_errs = tokenize(codigo_teste)
    if lex_errs:
        for err in lex_errs:
            print(err)
    else:
        arvore, erros = ASTBuilder(tokens, codigo_teste).build()
        if erros:
            for err in erros:
                print(err)
        else:
            print(json.dumps(arvore, indent=2, ensure_ascii=False))