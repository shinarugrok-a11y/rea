"""Extract per-symbol AST fingerprints from Python source using only the standard ast module.

Every function, async function, and class that sits directly in a module, class, or
function body becomes its own symbol, named by its dotted path (for example
``Parser.parse_header``). A parent's fingerprint leaves out the bodies of its nested
symbols, so editing one method does not also mark its class as changed. Everything that
is not a symbol body (imports, constants, top-level statements, and definitions nested
inside ``if``/``try`` blocks) belongs to the ``<module>`` pseudo-symbol or to the
enclosing symbol. Fingerprints come from ``ast.dump`` without line numbers, so pure
formatting and comment edits are ignored.
"""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass

MODULE_LEVEL_NAME = "<module>"
QUALIFIED_NAME_SEPARATOR = "."
DUPLICATE_MARKER = "#"
FIRST_DUPLICATE_NUMBER = 2
SIGNATURE_PART_SEPARATOR = "|"

SymbolNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
SYMBOL_NODE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True)
class SymbolFingerprint:
    """Normalized AST dumps for one symbol: its signature and its whole definition."""

    qualified_name: str
    signature_dump: str
    definition_dump: str


def collect_fingerprints(source: str) -> dict[str, SymbolFingerprint]:
    """Parse source and return a fingerprint for every symbol plus the module-level code."""
    module_tree = ast.parse(source)
    fingerprints: dict[str, SymbolFingerprint] = {}
    module_without_symbols = strip_nested_symbols(module_tree)
    fingerprints[MODULE_LEVEL_NAME] = SymbolFingerprint(
        qualified_name=MODULE_LEVEL_NAME,
        signature_dump="",
        definition_dump=ast.dump(module_without_symbols),
    )
    collect_from_body(module_tree.body, "", fingerprints)
    return fingerprints


def collect_from_body(
    statements: list[ast.stmt],
    name_prefix: str,
    fingerprints: dict[str, SymbolFingerprint],
) -> None:
    """Record a fingerprint for each symbol directly inside statements, then recurse."""
    for statement in statements:
        if not isinstance(statement, SYMBOL_NODE_TYPES):
            continue
        qualified_name = unique_name(name_prefix + statement.name, fingerprints)
        fingerprints[qualified_name] = fingerprint_symbol(qualified_name, statement)
        nested_prefix = qualified_name + QUALIFIED_NAME_SEPARATOR
        collect_from_body(statement.body, nested_prefix, fingerprints)


def unique_name(qualified_name: str, fingerprints: dict[str, SymbolFingerprint]) -> str:
    """Return qualified_name, suffixed with #2, #3, ... when the name was already used."""
    if qualified_name not in fingerprints:
        return qualified_name
    duplicate_number = FIRST_DUPLICATE_NUMBER
    candidate = f"{qualified_name}{DUPLICATE_MARKER}{duplicate_number}"
    while candidate in fingerprints:
        duplicate_number += 1
        candidate = f"{qualified_name}{DUPLICATE_MARKER}{duplicate_number}"
    return candidate


def base_qualified_name(qualified_name: str) -> str:
    """Drop any #N duplicate suffix so scope grants match every same-named definition."""
    marker_position = qualified_name.find(DUPLICATE_MARKER)
    if marker_position < 0:
        return qualified_name
    return qualified_name[:marker_position]


def fingerprint_symbol(qualified_name: str, symbol_node: SymbolNode) -> SymbolFingerprint:
    """Build the signature and definition dumps for one function or class node."""
    node_without_children = strip_nested_symbols(symbol_node)
    return SymbolFingerprint(
        qualified_name=qualified_name,
        signature_dump=signature_dump(symbol_node),
        definition_dump=ast.dump(node_without_children),
    )


def signature_dump(symbol_node: SymbolNode) -> str:
    """Return a normalized dump of the parts of a definition callers depend on."""
    signature_parts: list[str] = [type(symbol_node).__name__]
    for decorator in symbol_node.decorator_list:
        signature_parts.append(ast.dump(decorator))
    type_parameters = getattr(symbol_node, "type_params", [])
    for type_parameter in type_parameters:
        signature_parts.append(ast.dump(type_parameter))
    if isinstance(symbol_node, ast.ClassDef):
        for base_class in symbol_node.bases:
            signature_parts.append(ast.dump(base_class))
        for keyword in symbol_node.keywords:
            signature_parts.append(ast.dump(keyword))
        return SIGNATURE_PART_SEPARATOR.join(signature_parts)
    signature_parts.append(ast.dump(symbol_node.args))
    if symbol_node.returns is not None:
        signature_parts.append(ast.dump(symbol_node.returns))
    return SIGNATURE_PART_SEPARATOR.join(signature_parts)


def strip_nested_symbols(node: ast.AST) -> ast.AST:
    """Return a shallow copy of node whose body no longer holds directly nested symbols."""
    node_copy = copy.copy(node)
    original_body = getattr(node_copy, "body", None)
    if not isinstance(original_body, list):
        return node_copy
    kept_statements = []
    for statement in original_body:
        if not isinstance(statement, SYMBOL_NODE_TYPES):
            kept_statements.append(statement)
    node_copy.body = kept_statements
    return node_copy
