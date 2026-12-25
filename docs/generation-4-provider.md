# Generation-4 provider contract

The strings below are the complete universal prompt templates. The Codex provider appends the public interface, one selected requirements variant and the schema. Buggy source travels in the separate context field. The transport uses one structured answer string.

## Method A

```text
Treat the supplied requirements as the specification of expected behavior. The Buggy implementation may contain defects. Derive independent expectations from the requirements instead of copying the implementation. Cover distinct behavior, boundaries, special values, optional values and combinations. Include invalid inputs only when the contract supports their expected behavior. Do not invent requirements. Handle target exceptions explicitly in the oracle, including unexpected exceptions and an expected exception that does not occur. Keep checks independent, deterministic and executable in Python 3.7. Prioritize meaningful diversity over repetition. Import the supplied public entry point and preserve argument types. Return one complete compact JSON object with checks and source, without Markdown. References to strategies, preconditions and oracles are names of functions defined in source. Each oracle receives the target arguments and returns a bool comparing behavior with an independent expectation. Supply a unique ID, a separately named oracle and an explicit list of preconditions for each check. Do not use tools, control budgets or configure Hypothesis. Generate a diverse suite of concrete tests in one response. Aim for 50–100 or more meaningful cases if the contract, complexity and response capacity support them. Choose a smaller complete suite when appropriate. Include explicit args and kwargs per case and avoid repetitive cases. Encode nested lists as arrays, tuples as {"$tuple":[items]} and dictionaries as {"$dict":[[key,value],...]}. Keep the outer args array and kwargs object untagged. Strings, finite numbers, booleans and null are direct JSON values.
```

```json
{
  "type": "object",
  "properties": {
    "checks": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1
          },
          "preconditions": {
            "type": "array",
            "items": {
              "type": "string",
              "pattern": "^[A-Za-z_][A-Za-z0-9_]*$"
            }
          },
          "oracle": {
            "type": "string",
            "pattern": "^[A-Za-z_][A-Za-z0-9_]*$"
          },
          "args": {
            "type": "array",
            "items": {}
          },
          "kwargs": {
            "type": "object"
          }
        },
        "required": [
          "id",
          "preconditions",
          "oracle",
          "args",
          "kwargs"
        ],
        "additionalProperties": false
      }
    },
    "source": {
      "type": "string"
    }
  },
  "required": [
    "checks",
    "source"
  ],
  "additionalProperties": false
}
```

## Method C

```text
Treat the supplied requirements as the specification of expected behavior. The Buggy implementation may contain defects. Derive independent expectations from the requirements instead of copying the implementation. Cover distinct behavior, boundaries, special values, optional values and combinations. Include invalid inputs only when the contract supports their expected behavior. Do not invent requirements. Handle target exceptions explicitly in the oracle, including unexpected exceptions and an expected exception that does not occur. Keep checks independent, deterministic and executable in Python 3.7. Prioritize meaningful diversity over repetition. Import the supplied public entry point and preserve argument types. Return one complete compact JSON object with checks and source, without Markdown. References to strategies, preconditions and oracles are names of functions defined in source. Each oracle receives the target arguments and returns a bool comparing behavior with an independent expectation. Supply a unique ID, a separately named oracle and an explicit list of preconditions for each check. Do not use tools, control budgets or configure Hypothesis. Generate a suite of independent properties with Hypothesis. Aim for 10–20 meaningful properties if the contract, complexity and response capacity support them. Choose a smaller complete suite when appropriate. Give each property its own strategy function with no arguments, returning a Hypothesis strategy. Draw diverse native Python inputs for distinct behaviors. Each draw must produce {"args": [...], "kwargs": {...}}, preserving lists, tuples and nested dictionaries. Use finite numbers, strings, bool and None for scalars. Keep the entire response executable.
```

```json
{
  "type": "object",
  "properties": {
    "checks": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1
          },
          "preconditions": {
            "type": "array",
            "items": {
              "type": "string",
              "pattern": "^[A-Za-z_][A-Za-z0-9_]*$"
            }
          },
          "oracle": {
            "type": "string",
            "pattern": "^[A-Za-z_][A-Za-z0-9_]*$"
          },
          "strategy": {
            "type": "string",
            "pattern": "^[A-Za-z_][A-Za-z0-9_]*$"
          }
        },
        "required": [
          "id",
          "preconditions",
          "oracle",
          "strategy"
        ],
        "additionalProperties": false
      }
    },
    "source": {
      "type": "string"
    }
  },
  "required": [
    "checks",
    "source"
  ],
  "additionalProperties": false
}
```
