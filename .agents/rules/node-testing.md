# Testing Strategy (Node.js)

## Framework
- **Runner**: the project's test runner; a new project uses the built-in `node:test` with
  `node:assert/strict`.
- **Command**: `npm test` (or `pnpm test`), defined as the `test` script in `package.json`.

## Test Levels
### 1. Unit Tests (`tests/unit/`)
- **Scope**: Individual functions and classes.
- **Speed**: Must run fast.
- **Mocking**: Mock external dependencies, filesystem, and heavy computations.

### 2. Integration Tests (`tests/integration/`)
- **Scope**: Full pipeline or multi-component interactions.
- **Golden Files**: Compare outputs against expected data in `tests/data/`.

### 3. Verification
- **Mandatory Check**: Must run verification suite before PR.
- **Criteria**:
  - 100% Success Rate.

### 4. Lint (Mandatory)
Run before every PR; both must exit 0:

```bash
npm run lint
npm run format:check
```

A pnpm project runs the same scripts with `pnpm run`. Lint failures block PR the same way test
failures do.

## Rules
- **No Regression**: Every bug fix requires a test case.
- **CI/CD**: Tests must pass in CI after a frozen-lockfile install.
- **No Focused Tests**: Never commit `.only`, and never skip a failing test to make a run pass.
