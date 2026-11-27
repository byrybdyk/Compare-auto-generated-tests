import ast
import re
from pathlib import Path


def model_source(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    nodes = {node.name: node for node in ast.parse(source).body
             if isinstance(node, ast.FunctionDef)}
    selected = [nodes[name] for name in ("parse_filesize", "_match_one", "match_str")]
    # Omit the complete upstream comment that links to historical issue data.
    return "\n\n".join(
        "".join(line for line in lines[node.lineno - 1:node.end_lineno]
                if not re.match(r"^\s*# (If the original field|a number|and process comparison|https://)", line))
        for node in selected
    )


if __name__ == "__main__":
    import sys

    sys.stdout.write(model_source(Path(sys.argv[1])))
