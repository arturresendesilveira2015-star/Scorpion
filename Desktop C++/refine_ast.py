import re
import json
from lexer import tokenize
from scorpion_ast import ASTBuilder

class ExpressionParser:
    """Converte strings de expressões/instruções em nós estruturados de AST."""

    TOKEN_RE = re.compile(
        r'\s*(?:'
        r'(?P<STRING>"(?:\\.|[^"\\])*")|'
        r'(?P<NUMBER>\b(?:0[xX][0-9a-fA-F]+|0[bB][01]+|\d+(?:\.\d+)?)\b)|'
        r'(?P<BOOL>\b(?:true|false)\b)|'
        r'(?P<OP><<=|>>=|<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^=|==|!=|<=|>=|&&|\|\||\+\+|--|[=+\-*/%<>!&|^~])|'
        r'(?P<PUNCT>[(),.\[\]])|'
        r'(?P<ID>[a-zA-Z_][a-zA-Z0-9_]*)'
        r')'
    )

    ASSIGN_OPS = ('=', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '<<=', '>>=')

    # Precedencia igual a do C++, da mais fraca para a mais forte
    BINARY_LEVELS = (
        ('||',), ('&&',), ('|',), ('^',), ('&',), ('==', '!='),
        ('<', '>', '<=', '>='), ('<<', '>>'), ('+', '-'), ('*', '/', '%'),
    )

    def __init__(self, expr_str: str):
        self.tokens = []
        for m in self.TOKEN_RE.finditer(expr_str):
            kind = m.lastgroup
            val = m.group(kind)
            self.tokens.append((kind, val))
        self.pos = 0

    def current(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ('EOF', '')

    def peek(self, offset=1):
        idx = self.pos + offset
        return self.tokens[idx] if idx < len(self.tokens) else ('EOF', '')

    def consume(self, expected_val=None):
        tok = self.current()
        if expected_val and tok[1] != expected_val:
            raise ValueError(f"Expected '{expected_val}', got '{tok[1]}'")
        self.pos += 1
        return tok

    def parse_statement(self) -> dict:
        eq_idx = self._find_top_level_equals()
        if eq_idx != -1:
            target = self.parse_postfix()
            op = self.consume()[1]
            value = self.parse_expression()
            return {
                "var_attribution": {
                    "op": op,
                    "target": target,
                    "value": value
                }
            }

        expr = self.parse_expression()
        if "func_call" in expr or "method_call" in expr or "unary_op" in expr:
            return expr
        return {"expression_stmt": expr}

    def _find_top_level_equals(self) -> int:
        depth = 0
        for i in range(self.pos, len(self.tokens)):
            kind, val = self.tokens[i]
            if val in ('(', '['):
                depth += 1
            elif val in (')', ']'):
                depth -= 1
            elif depth == 0 and val in self.ASSIGN_OPS:
                return i
        return -1
    def parse_expression(self) -> dict:
        return self.parse_binary(0)

    def parse_binary(self, level: int) -> dict:
        if level == len(self.BINARY_LEVELS):
            return self.parse_unary()
        left = self.parse_binary(level + 1)
        while self.current()[1] in self.BINARY_LEVELS[level]:
            op = self.consume()[1]
            right = self.parse_binary(level + 1)
            left = {"binary_op": {"op": op, "left": left, "right": right}}
        return left

    def parse_unary(self) -> dict:
        if self.current()[1] in ('-', '!', '~', '++', '--'):
            op = self.consume()[1]
            operand = self.parse_unary()
            return {"unary_op": {"op": op, "operand": operand, "prefix": True}}
        return self.parse_postfix()
    def parse_postfix(self) -> dict:
        node = self.parse_primary()

        while True:
            tok_val = self.current()[1]

            if tok_val == '.':
                self.consume('.')
                member = self.consume()[1]
                if self.current()[1] == '(':
                    args = self.parse_arg_list()
                    node = {
                        "method_call": {
                            "object": node,
                            "method": member,
                            "args": args
                        }
                    }
                else:
                    node = {
                        "member_access": {
                            "object": node,
                            "member": member
                        }
                    }

            elif tok_val == '[':
                self.consume('[')
                index = self.parse_expression()
                self.consume(']')
                node = {
                    "index_access": {
                        "target": node,
                        "index": index
                    }
                }

            elif tok_val == '(' and "identifier" in node:
                args = self.parse_arg_list()
                node = {
                    "func_call": {
                        "name": node["identifier"],
                        "args": args
                    }
                }

            elif tok_val in ('++', '--'):
                op = self.consume()[1]
                node = {"unary_op": {"op": op, "operand": node, "prefix": False}}

            else:
                break

        return node

    def parse_primary(self) -> dict:
        kind, val = self.current()

        if val == '(':
            self.consume('(')
            expr = self.parse_expression()
            self.consume(')')
            return expr
        elif kind == 'NUMBER':
            self.consume()
            if val[:2].lower() in ('0x', '0b'):
                num_val = val
            else:
                num_val = float(val) if '.' in val else int(val)
            return {"literal": {"type": "float" if '.' in val else "int", "value": num_val}}
        elif kind == 'STRING':
            self.consume()
            return {"literal": {"type": "String", "value": val[1:-1]}}
        elif kind == 'BOOL':
            self.consume()
            return {"literal": {"type": "bool", "value": val == "true"}}
        elif kind == 'ID':
            self.consume()
            return {"identifier": val}
        else:
            self.consume()
            return {"raw_token": val}

    def parse_arg_list(self) -> list:
        self.consume('(')
        args = []
        while self.current()[0] != 'EOF' and self.current()[1] != ')':
            if self.current()[1] == ',':
                self.consume(',')
                continue
            args.append(self.parse_expression())
        self.consume(')')
        return args
class ASTRefiner:
    """Percorre toda a AST gerada pelo parser e refina nós crus em estruturas tipadas."""

    def refine(self, ast: dict) -> dict:
        refined = {
            "environment": {
                "defines": ast["environment"]["defines"],
                "native": ast["environment"].get("native", []),
                "classes": [self._refine_class(c) for c in ast["environment"]["classes"]],
                "functions": [self._refine_function(f) for f in ast["environment"]["functions"]],
            },
            "head": self._refine_block(ast["head"]),
            "body": self._refine_block(ast["body"]),
        }

        print("AST Refiner INFO: AST was refined with no issues.")

        return refined

    def _refine_class(self, cls_node: dict) -> dict:
        c = cls_node["class"]
        return {
            "class": {
                "name": c["name"],
                "attributes": self._refine_block(c["attributes"]),
                "methods": [self._refine_function(m) for m in c["methods"]],
            }
        }

    def _refine_function(self, fn_node: dict) -> dict:
        f = fn_node["function"]
        end_ret = None
        if f["end_return"] is not None:
            end_ret = ExpressionParser(f["end_return"]).parse_expression()

        return {
            "function": {
                "name": f["name"],
                "return_type": f["return_type"],
                "return_list_size": f.get("return_list_size"),
                "return_list_element_type": f.get("return_list_element_type"),
                "params": f["params"],
                "body": self._refine_block(f["body"]),
                "end_return": end_ret,
            }
        }

    def _refine_block(self, statements: list) -> list:
        refined_stmts = []
        for stmt in statements:
            if "statement" in stmt:
                raw_expr = stmt["statement"]["expression"]
                refined_stmts.append(ExpressionParser(raw_expr).parse_statement())

            elif "var_decl" in stmt:
                vd = stmt["var_decl"].copy()
                if vd.get("value") is not None:
                    vd["value"] = ExpressionParser(vd["value"]).parse_expression()
                refined_stmts.append({"var_decl": vd})

            elif "if" in stmt:
                new_if = {
                    "if": {
                        "condition": ExpressionParser(stmt["if"]["condition"]).parse_expression(),
                        "body": self._refine_block(stmt["if"]["body"]),
                    }
                }
                if "elif" in stmt:
                    new_if["elif"] = [
                        {
                            "condition": ExpressionParser(e["condition"]).parse_expression(),
                            "body": self._refine_block(e["body"]),
                        }
                        for e in stmt["elif"]
                    ]
                if "else" in stmt:
                    new_if["else"] = {"body": self._refine_block(stmt["else"]["body"])}
                refined_stmts.append(new_if)

            elif "while" in stmt:
                refined_stmts.append({
                    "while": {
                        "condition": ExpressionParser(stmt["while"]["condition"]).parse_expression(),
                        "body": self._refine_block(stmt["while"]["body"]),
                    }
                })

            elif "for" in stmt:
                f = stmt["for"]
                init_node = self._refine_for_init(f["init"])
                refined_stmts.append({
                    "for": {
                        "init": init_node,
                        "condition": ExpressionParser(f["condition"]).parse_expression(),
                        "step": ExpressionParser(f["step"]).parse_statement(),
                        "body": self._refine_block(f["body"]),
                    }
                })

            else:
                refined_stmts.append(stmt)

        return refined_stmts

    def _refine_for_init(self, init_str: str) -> dict:
        parts = init_str.strip().split()
        if len(parts) >= 4 and parts[2] == '=':
            vtype = parts[0]
            vname = parts[1]
            val_expr = " ".join(parts[3:])
            return {
                "var_decl": {
                    "type": vtype,
                    "name": vname,
                    "value": ExpressionParser(val_expr).parse_expression(),
                }
            }
        return ExpressionParser(init_str).parse_statement()