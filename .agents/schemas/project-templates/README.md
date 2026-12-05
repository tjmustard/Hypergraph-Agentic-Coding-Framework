<!--
README standard. `python3 .agents/scripts/hyper_readme.py check` reads this file.

Fixed by the standard (keep as it is):
- the section order: banner, pitch block, badges, introduction, Features, your other sections,
  Roadmap, References, License;
- the headings "Features" (no version in it), "Roadmap" with "Built" and "Planned", and "References";
- the pitch shape: the two hacf:pitch marker comments, an intro that names no version and ends with
  a colon, then one bullet per released version, oldest first, each ending "(vX.Y.Z);" and the last
  "(vX.Y.Z).";
- the Features shape: one "### <title> (vX.Y.Z)" subsection per released version, oldest first;
- citations move with the item: a Built entry keeps, as indented lines, the citations it had under Planned (the rule in the doc seat's release refresh);
- the References section.

Set per project: the name, the tagline, the intro, the badge slug (owner/repository) and the
Features content.

Images (`python3 .agents/scripts/hyper_media.py icon|banner <master>` makes the sizes):
embed the size just above the displayed size (for example `icon-256.webp` for a 128 px display).

Until the v0.1.0 release, Features and Built name v0.1.0 while docs/ROADMAP.md lists it as Planned.
-->

<div align="center">
    <!-- <img src="assets/brand/icon-256.webp" alt="{{PROJECT_NAME}} icon" width="128"/> -->
    <h1>{{PROJECT_NAME}}</h1>
    <h3><em>{{PROJECT_DESCRIPTION}}</em></h3>
</div>

<p align="center">
    <!-- <img src="assets/brand/banner-1280x720.webp" alt="{{PROJECT_NAME}} banner" width="640"/> -->
</p>

<!-- hacf:pitch -->
<p align="center">
    <strong>{{PROJECT_NAME}} is {{ONE_LINE_WHAT_IT_IS}}. {{HOW_IT_WORKS}} It covers {{THE_PATH_OR_SCOPE}}:</strong>
</p>

<!-- one bullet per released version, oldest first -->
- {{SHORT_CLAUSE}} (v0.1.0).
<!-- /hacf:pitch -->

<p align="center">
    <a href="https://github.com/{{REPO_SLUG}}/releases/latest"><img src="https://img.shields.io/badge/release-v0.1.0-blue" alt="Latest Release"/></a>
    <a href="https://github.com/{{REPO_SLUG}}/stargazers"><img src="https://img.shields.io/github/stars/{{REPO_SLUG}}?style=social" alt="GitHub stars"/></a>
    <a href="https://github.com/{{REPO_SLUG}}/blob/main/LICENSE"><img src="https://img.shields.io/github/license/{{REPO_SLUG}}" alt="License"/></a>
</p>

---

## Table of Contents

- [🤔 What is {{PROJECT_NAME}}?](#-what-is-{{PROJECT_NAME}})
- [✨ Features](#-features)
- [⚡ Get Started](#-get-started)
- [📚 Core Architecture](#-core-architecture)
- [📂 Directory Structure](#-directory-structure)
- [🤖 Supported Integrations & Commands](#-supported-integrations--commands)
- [📖 Detailed Tutorials & Scripts](#-detailed-tutorials--scripts)
- [ Support](#-support)
- [🗺️ Roadmap](#️-roadmap)
- [📚 References](#-references)
- [📄 License](#-license)

## 🤔 What is {{PROJECT_NAME}}?

[Insert a detailed explanation of the problem this project solves and its high-level approach.]

## ✨ Features

### {{SHORT_TITLE}} (v0.1.0)
- **{{FEATURE_NAME}}**: {{FEATURE_DESCRIPTION}}.

## ⚡ Get Started

### 1. Prerequisites

- **Python & uv**: Ensure you have Python 3.10+ and the [uv](https://docs.astral.sh/uv/) package manager installed.

### 2. Install

[Insert installation instructions]

```bash
# Example
uv sync
```

## 📚 Core Architecture

[Explain the main architectural concepts and components of the system.]

## 📂 Directory Structure

- `src/` - Core system components.
- `tests/` - Integration and unit tests.
- `scratch/` - Utilities and test scripts.
- `docs/` - Comprehensive tutorials and guides.
- `spec/` - Product Requirements Documents and system architecture.

## 🤖 Supported Integrations & Commands

This project is built using the Hypergraph Agentic Coding Framework. The following slash commands are available to AI agents:

| Command | Description |
|---|---|
| `/hyper-architect` | Extract requirements and generate PRD |
| `/hyper-audit` | Verify codebase against system specifications |
| `/hyper-document` | Synchronize documentation suite with codebase |
| `/hyper-execute` | Implement the current plan updating the hypergraph |

*(See the `.agents/skills/` directory for the full list of available commands).*

## 📖 Detailed Tutorials & Scripts

> [!NOTE]
> Want to use this system programmatically in your own scripts, or need a deeper dive into the workflow?  
> **Check out the comprehensive [Tutorial](docs/TUTORIAL.md).**

##  Support

For support, bug reports, or feature requests, please open a GitHub issue. 

## 🗺️ Roadmap

The plan is kept in [docs/ROADMAP.md](docs/ROADMAP.md).

### Built
- v0.1.0: {{FIRST_RELEASE_TITLE}}
  - {{CITATION, carried from Planned, if it had one}}

### Planned

## 📚 References

List every paper or source that this project's methods, equations, parameters or test oracles rely
on: a full citation, the DOI, and what it is used for. Never invent a citation, and do not commit
copyrighted PDFs.

## 📄 License

This project is licensed under the terms of the MIT open source license. Please refer to the [LICENSE](./LICENSE) file for the full terms.
