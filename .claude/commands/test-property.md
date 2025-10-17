I'll give you a property (LTL formula) and a scenario. Generate a minimal TLA+ spec to test whether the property holds, then run Apalache on it using:

```bash
docker run --rm -v $(pwd):/var/apalache ghcr.io/apalache-mc/apalache check <spec>.tla
```

Create the spec in a temporary file, run the check, and report:
- Whether the property holds
- Any counterexamples found
- Interpretation of the results

Keep the spec minimal and focused on testing just the property in question.
