import re
import sys
from pathlib import Path

BLOCKER_RULES = [
    (
        "to_str_clone",
        re.compile(r"\.to_str\s*\([^)]*\)\s*\??\s*\.clone\s*\("),
        "Drop `.clone()`: `to_str()` already returns an owned `str`.",
    ),
    (
        "move_from_index",
        re.compile(r"\bmove\s+[A-Za-z_][A-Za-z0-9_]*\s*\["),
        "Cannot move out of index place; use `std.Vec.take(mut v, i)` or `std.Vec.replace(mut v, i, move x)`.",
    ),
    (
        "append_cloned",
        re.compile(r"\bappend_cloned\s*\("),
        "Use `Vec.append_move(mut v, move more)` or `Vec.append_copy(mut v, more)`.",
    ),
    (
        "vec_slice",
        re.compile(r"\bVec\.slice\s*\("),
        "Use `v.view_of()[a..b]` or `v.slice_mut(a, b)` instead of allocating `Vec.slice`.",
    ),
    (
        "borrowed_key_clone",
        re.compile(r"\.(?:contains|contains_str|contains_bytes|remove|shift_remove)\s*\([^()\n]*\.clone\s*\("),
        "Drop `.clone()`: key argument is already borrowed.",
    ),
]

ADVISORY_RULES = [
    (
        "unannotated_slice_let",
        re.compile(r"^\s*let\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*[A-Za-z_][A-Za-z0-9_.]*\[[^\]\n]*\.\.[^\]\n]*\]\s*$"),
        "Annotate `let name: view str = s[a..b]` (or `view [T]`) to avoid an allocating copy.",
    ),
    (
        "silent_clone_map_or_set",
        re.compile(r"\.(?:get_str|lookup|lookup_str|lookup_bytes|key_at|value_at|at_index|items|entries|keys|values)\s*\("),
        "Audit receiver: `Map`/`OrderedMap`/`Set` defaults clone; prefer `*_view` / `for_each` / `into_entries`.",
    ),
    (
        "unseeded_map",
        re.compile(r"\b(?:std\.)?(?:Map|Set|OrderedMap)\.(?:new|with_capacity)\b"),
        "Use `std.SecureMap` if keys come from users or the network (HashDoS protection).",
    ),
    (
        "vec_or_json_get",
        re.compile(r"\.(?:get|at|find|filter|slice)\s*\("),
        "Check receiver: `std.Vec.get`/`slice`/`find`/`filter` and `std.json.Value.get`/`at` clone; `std.buf.get` and `http.ClientHeaders.get` do not.",
    ),
    (
        "option_linear_borrow",
        re.compile(r"\bif\s+[A-Za-z_][A-Za-z0-9_]*\s+is\s+\.Some\("),
        "If holding a `linear` value, use `if move x is .Some(v)` or `let .Some(v) = x else { return }`.",
    ),
]


def mask_non_code(source: str) -> str:
    out = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i : i + 2]
        if nxt == "//":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if source.startswith('"""', i):
            out.append("   ")
            i += 3
            while i < n and not source.startswith('"""', i):
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("   ")
                i += 3
            continue
        if ch == "r" and i + 1 < n and source[i + 1] in ('"', "#"):
            j = i + 1
            hashes = 0
            while j < n and source[j] == "#":
                hashes += 1
                j += 1
            if j < n and source[j] == '"':
                end_tok = '"' + ("#" * hashes)
                out.append(" " * (j - i + 1))
                i = j + 1
                while i < n and not source.startswith(end_tok, i):
                    out.append("\n" if source[i] == "\n" else " ")
                    i += 1
                if i < n:
                    out.append(" " * len(end_tok))
                    i += len(end_tok)
                continue
        if ch in ("c", "b") and i + 1 < n and source[i + 1] == '"':
            out.append("  ")
            i += 2
            while i < n and source[i] != '"':
                if source[i] == "\\" and i + 1 < n:
                    out.append("\n" if source[i + 1] == "\n" else "  ")
                    i += 2
                    continue
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n and source[i] != '"':
                if source[i] == "\\" and i + 1 < n:
                    out.append("\n" if source[i + 1] == "\n" else "  ")
                    i += 2
                    continue
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                i += 1
            continue
        if ch == "'":
            out.append(" ")
            i += 1
            while i < n and source[i] != "'":
                if source[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


LINEAR_TYPE_HINT = re.compile(
    r"\b(?:linear\s+(?:struct|enum)|std\.os\.Fd|std\.sync\.Shared|Shared<|Mutex<|Channel<|bsqlite\.Statement|bsqlite\.Database|std\.gen\.Handle|std\.crypto\.Secret)\b"
)
DOCNODE_BINDING = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:std\.json\.)?DocNode\b")
ROOT_BINDING = re.compile(r"\blet\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[A-Za-z_][A-Za-z0-9_.]*\.root\s*\(")
NON_LINEAR_OPT_BINDING = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:std\.)?Option<\s*(?:str|view\s+str|bool|u8|u16|u32|u64|i8|i16|i32|i64|f32|f64)\s*>"
)
DOCNODE_MATCH_PROPAGATE = re.compile(r"\blet\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*match\s+[A-Za-z_][A-Za-z0-9_.]*\.get\s*\(")
DOC_PARSE_BINDING = re.compile(r"\blet\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*.*?(?:std\.json\.)?Doc\.parse\s*\(")
ROOT_DOT_GET = re.compile(r"\.root\s*\(\s*\)\.(?:get|at)\s*\(")
VEC_OR_JSON_VALUE_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.(?:get|at|find|filter|slice)\s*\(")
IF_IS_SOME = re.compile(r"\bif\s+([A-Za-z_][A-Za-z0-9_]*)\s+is\s+\.Some\(")
NON_CLONING_RECV = re.compile(r"\b(?:tasks|sessions|events|store|headers|req|resp|buf)\.(?:get|at)\s*\(")


def collect_docnode_vars(masked: str) -> set[str]:
    doc_vars: set[str] = set()
    doc_vars.update(DOCNODE_BINDING.findall(masked))
    doc_vars.update(ROOT_BINDING.findall(masked))
    doc_vars.update(DOC_PARSE_BINDING.findall(masked))
    # Propagate through `if x.get(...) is .Some(child)` and `let child = match x.get(...)`
    # when the file parses `std.json.Doc` / uses `DocNode` and does not use `std.json.Value`.
    if "DocNode" in masked or "Doc.parse" in masked:
        if "std.json.Value" not in masked:
            changed = True
            while changed:
                changed = False
                for m in re.finditer(
                    r"\b([A-Za-z_][A-Za-z0-9_]*)(?:\.root\(\))?\.(?:get|at)\s*\([^()\n]*\)\s+is\s+\.Some\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)",
                    masked,
                ):
                    recv, child = m.group(1), m.group(2)
                    if (recv in doc_vars or "root()" in m.group(0)) and child not in doc_vars:
                        doc_vars.add(child)
                        changed = True
                for m in re.finditer(
                    r"\b([A-Za-z_][A-Za-z0-9_]*)\s+is\s+\.Some\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)",
                    masked,
                ):
                    if m.group(1) in doc_vars and m.group(2) not in doc_vars:
                        doc_vars.add(m.group(2))
                        changed = True
                for m in DOCNODE_MATCH_PROPAGATE.finditer(masked):
                    if m.group(1) not in doc_vars:
                        doc_vars.add(m.group(1))
                        changed = True
    return doc_vars


def check_text(source: str) -> list[tuple[int, str, str, str]]:
    masked = mask_non_code(source)
    has_linear_types = bool(LINEAR_TYPE_HINT.search(masked))
    docnode_vars = collect_docnode_vars(masked)
    non_linear_opts = set(NON_LINEAR_OPT_BINDING.findall(masked))
    uses_doc_not_value = ("DocNode" in masked or "Doc.parse" in masked) and "std.json.Value" not in masked
    findings = []
    for line_no, line in enumerate(masked.splitlines(), 1):
        for rule_id, pattern, message in BLOCKER_RULES:
            if pattern.search(line):
                findings.append((line_no, "error", rule_id, message))
        for rule_id, pattern, message in ADVISORY_RULES:
            if rule_id == "vec_or_json_get":
                if not pattern.search(line):
                    continue
                if ROOT_DOT_GET.search(line):
                    continue
                if NON_CLONING_RECV.search(line):
                    continue
                m = VEC_OR_JSON_VALUE_CALL.search(line)
                if m and (m.group(1) in docnode_vars):
                    continue
                if uses_doc_not_value and ".get(" in line:
                    # DocNode.get/at are zero-copy handle lookups, not Value.get clones.
                    continue
                if re.search(r"\bfn\s+[A-Za-z_][A-Za-z0-9_.]*\s*\(", line):
                    continue
                if ".find(" in line and not re.search(r"\.find\s*\([^)]*=>", line):
                    # str.find(needle) searches substrings without cloning; Vec.find takes a closure.
                    if not re.search(r"\.find\s*\(\s*\{", line):
                        continue
                findings.append((line_no, "warn", rule_id, message))
                continue
            if rule_id == "option_linear_borrow":
                m = IF_IS_SOME.search(line)
                if not m:
                    continue
                if not has_linear_types or m.group(1) in non_linear_opts:
                    continue
                findings.append((line_no, "warn", rule_id, message))
                continue
            if pattern.search(line):
                findings.append((line_no, "warn", rule_id, message))
    return findings


def check_file(path: Path) -> list[tuple[int, str, str, str]]:
    return check_text(path.read_text(encoding="utf-8"))


def collect_files(targets: list[str]) -> list[Path]:
    files = []
    for raw in targets:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"path not found: {raw}")
        if p.is_dir():
            found = sorted(p.rglob("*.blood"))
            if not found:
                raise FileNotFoundError(f"no .blood files found under: {raw}")
            files.extend(found)
        else:
            files.append(p)
    if not files:
        raise FileNotFoundError("no input files provided")
    return files


def main(argv: list[str]) -> int:
    strict = False
    targets = []
    for arg in argv:
        if arg == "--strict":
            strict = True
        else:
            targets.append(arg)
    if not targets:
        print("usage: python3 audit_ownership.py [--strict] <file-or-dir>...", file=sys.stderr)
        return 2
    try:
        files = collect_files(targets)
    except (FileNotFoundError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    blockers = 0
    advisories = 0
    for f in files:
        try:
            findings = check_file(f)
        except OSError as exc:
            print(f"error: cannot read {f}: {exc}", file=sys.stderr)
            return 2
        for line_no, level, rule_id, message in findings:
            print(f"{f}:{line_no}: [{level}] {rule_id}: {message}")
            if level == "error":
                blockers += 1
            else:
                advisories += 1
    if blockers > 0 or (strict and advisories > 0):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
