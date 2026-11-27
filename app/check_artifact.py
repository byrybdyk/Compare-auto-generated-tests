import ast
import json


def read_check(code: str) -> dict:
    """Read the Method A artifact metadata without running generated code."""
    try:
        nodes = ast.parse(code).body
        compile(code, "checks.py", "exec")
        assignments = [
            node.value for node in nodes
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "CHECK"
                    for target in node.targets)
        ]
        if len(assignments) != 1:
            raise ValueError("Expected one CHECK declaration")
        check = ast.literal_eval(assignments[0])
        if (not isinstance(check, dict) or set(check) != {"id", "arguments", "preconditions"}
                or not isinstance(check["id"], str) or not check["id"]
                or not isinstance(check["arguments"], list)
                or not isinstance(check["preconditions"], list)
                or not all(isinstance(item, str) and item for item in check["preconditions"])):
            raise ValueError("Invalid check metadata")
        functions = {node.name for node in nodes if isinstance(node, ast.FunctionDef)}
        if check["preconditions"] and "precondition" not in functions:
            raise ValueError("Declared preconditions require a predicate")
        if "oracle" not in functions:
            raise ValueError("Artifact must define an oracle")
        return json.loads(json.dumps(check, allow_nan=False))
    except (SyntaxError, TypeError) as error:
        raise ValueError("Invalid Method A artifact") from error
