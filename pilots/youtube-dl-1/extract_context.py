import ast
import re
from pathlib import Path


def model_source(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    body = ast.parse(source).body
    chunks = {}
    for node, following in zip(body, body[1:]):
        if isinstance(node, ast.FunctionDef):
            chunks[node.name] = "".join(lines[node.lineno - 1:following.lineno - 1]).rstrip() + "\n"

    selected = "\n\n".join(chunks[name] for name in ("parse_filesize", "_match_one", "match_str"))
    # Omit the complete upstream comment that links to historical issue data.
    return re.sub(
        r"(?m)^ +# If the original field[^\n]*\n +# a number[^\n]*\n"
        r" +# and process comparison[^\n]*\n +# https://[^\n]*\n",
        "",
        selected,
    )


if __name__ == "__main__":
    import sys

    sys.stdout.write(model_source(Path(sys.argv[1])))
