---
trigger: always_on
glob: "**/*.{js,mjs,cjs,ts,mts,cts,jsx,tsx}"
description: Node.js standards for [Project Name]
---

# Node.js Standards ([Project Name])

## Tech Stack
- **Runtime**: an active LTS release of Node.js, declared in `package.json` `engines.node`.
- **Language**: TypeScript with `strict` on where the project uses TypeScript; otherwise
  JavaScript with JSDoc types on exported functions.
- **Modules**: ES modules (`"type": "module"`) for new code. Do not mix module systems in a file.

## Code Style
- **Types**: REQUIRED for the arguments and return values of every exported function.
- **Docs**: JSDoc on every exported function, class and type.
- **Paths**: `node:path` and `node:url` ONLY. No string concatenation for paths.
- **Built-ins**: import them with the `node:` prefix.
- **Async**: `async`/`await`. Never leave a promise unhandled.

## Linting and Formatting

Use the linter and formatter the project already has; a new project uses `eslint` and `prettier`.
Declare them as dev dependencies and expose them as `package.json` scripts. Both must exit 0
before every PR:
- `npm run lint` (or `pnpm run lint`)
- `npm run format:check` (or `pnpm run format:check`)

A TypeScript project also runs `tsc --noEmit`.

## Architectural Constraints
- **Functions**: Pure functions. No side effects. Deterministic where possible.
- **Dependency Isolation**:
  - `core/` should NOT import from implementation details.
  - `utils/` should remain generic.

## Anti-Patterns
- **Global State**: Mutable module-level variables are FORBIDDEN.
- **Console Debugging**: Use a logger or return structured errors.
- **Swallowed Errors**: Never an empty `catch`. Handle the error or rethrow it with its `cause`.
