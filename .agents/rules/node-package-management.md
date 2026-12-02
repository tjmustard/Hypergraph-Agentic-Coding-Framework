---
trigger: always_on
glob: "**/*"
description: Standard for Package Management in Node.js (npm or pnpm)
---

# Package Management Standards (npm / pnpm)

## 1. The Single Source of Truth
- **Manifest**: `package.json` is the ONLY source of truth for dependencies and scripts.
- **Lockfile**: exactly one of `package-lock.json` (npm) or `pnpm-lock.yaml` (pnpm), committed
  and kept in sync.
- **One Manager**: the lockfile decides which one. Never add a second lockfile or switch managers
  without the person's approval. A new project uses npm.

## 2. Dependency Management
- **Adding Packages**: ALWAYS use `npm install <package>` or `pnpm add <package>`.
  - *Bad*: Manually editing the dependency lists in `package.json`.
  - *Bad*: `npm install -g` for a tool the project needs.
- **Dev Dependencies**: `npm install --save-dev <package>` or `pnpm add --save-dev <package>`
  for testing and linting tools.

## 3. Environment
- **Node Version**: the one `package.json` `engines.node` (and any version file) declares.
- **Execution**: Run tools through scripts (`npm run <script>`, `pnpm run <script>`) or with
  `npm exec` / `pnpm exec`.

## 4. Workflows
- **Install**: `npm ci` or `pnpm install --frozen-lockfile` to install from the lockfile.
- **Update**: `npm update` or `pnpm update`, then run the tests and commit the lockfile.
- **Audit**: `npm audit` or `pnpm audit` before a release.
