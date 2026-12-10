"""Translate variant 20 configuration declarations from stdin to YAML."""

import argparse
import operator
import sys
from copy import deepcopy
from pathlib import Path

import yaml
from lark import Lark, UnexpectedInput

GRAMMAR = Path(__file__).with_name("config.lark")
PARSER = Lark.open(
    str(GRAMMAR), parser="lalr", propagate_positions=True,
    maybe_placeholders=False,
)
BINARY = {"+": operator.add, "-": operator.sub, "mod()": operator.mod}
BINARY_ARITY = 2
RESULT_COUNT = 1


class ConfigError(ValueError):
    """Report a source location and a user-facing diagnostic."""

    def __init__(self, line, column, message):
        """Format the position and explanation for the command line."""
        super().__init__(f"Строка {line}, столбец {column}. {message}")


def fail(node, message):
    """Raise a diagnostic at the beginning of a syntax tree node."""
    raise ConfigError(node.meta.line, node.meta.column, message)


def apply_operation(node, stack, messages):
    """Apply one postfix operator to the evaluation stack."""
    op = str(node.children[0])
    if op == "print()":
        if not stack:
            fail(node, "Для print() требуется одно значение.")
        messages.append(str(stack[-1]))
        return
    if len(stack) < BINARY_ARITY:
        fail(node, f"Для {op} требуется два операнда.")
    right, left = stack.pop(), stack.pop()
    if not isinstance(left, int) or not isinstance(right, int):
        fail(node, f"Операция {op} принимает только числа.")
    if op == "mod()" and not right:
        fail(node, "Остаток от деления на ноль не определён.")
    stack.append(BINARY[op](left, right))


def expression(node, constants, messages):
    """Evaluate a postfix expression and check its final stack size."""
    stack = []
    for item in node.children:
        if item.data == "operation":
            apply_operation(item, stack, messages)
        else:
            stack.append(evaluate(item, constants, messages))
    if len(stack) != RESULT_COUNT:
        fail(node, "Выражение должно дать ровно одно значение.")
    return stack.pop()


def evaluate(node, constants, messages):
    """Resolve a literal, array, named constant or nested expression."""
    if node.data == "array":
        return [evaluate(item, constants, messages) for item in node.children]
    if node.data == "expression":
        return expression(node, constants, messages)
    token = node.children[0]
    if node.data == "reference":
        if token not in constants:
            fail(node, f"Неизвестная константа {token}.")
        return deepcopy(constants[token])
    if node.data == "number":
        return int(token)
    return str(token)[2:-1]


def translate(source):
    """Return a YAML document and the ordered output of print() calls."""
    try:
        tree = PARSER.parse(source)
    except UnexpectedInput as error:
        raise ConfigError(
            error.line, error.column, "Ошибка синтаксиса."
        ) from error
    constants, messages = {}, []
    for declaration in tree.children:
        name, value = declaration.children
        if name in constants:
            fail(declaration, f"Повторное объявление {name}.")
        constants[str(name)] = evaluate(value, constants, messages)
    document = yaml.safe_dump(constants, allow_unicode=True, sort_keys=False)
    return document, messages


def main():
    """Read stdin, write YAML to stdout and diagnostics to stderr."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        document, messages = translate(sys.stdin.read())
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    for message in messages:
        print(message, file=sys.stderr)
    sys.stdout.write(document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
