---
name: build123d-reference
description: How to look up build123d, bd_warehouse, ocp_vscode and three-cad-viewer APIs in this repo's vendored offline docs, which match the installed versions exactly. Use before writing any build123d call you are not certain about (signatures, selectors, enums, joints, export/import, fasteners and threads), and when code fails with an AttributeError, TypeError or unexpected geometry.
---

# build123d reference lookup

build123d changes between releases, and memory of its API is often wrong for the
installed version. This repo vendors docs for **exactly the installed versions**
(`cad doctor` checks this). Look things up there before writing unfamiliar code.

## Where to look, in order

1. **API index** (generated from the installed package, always correct):
   `toolchain/docs/build123d-api-index.md`. Every public name with its signature
   and first docstring line; classes list their own methods and properties
   (inherited ones are under the base class named in the heading).

   ```bash
   grep -n "^### Box\|^- \`fillet(" toolchain/docs/build123d-api-index.md
   ```

2. **build123d docs and examples** at the installed tag:
   `toolchain/docs/build123d-[0-9]*/docs/*.rst` (concepts, builders, selectors,
   joints, import/export, cheat sheet `cheat_sheet.rst`, tips `tips.rst`) and
   `toolchain/docs/build123d-[0-9]*/examples/*.py` (working code).

   ```bash
   grep -rn "filter_by_position" toolchain/docs/build123d-[0-9]*/
   ```

3. **For a full docstring**, ask the installed package itself:
   `python -c "import build123d as b; help(b.Box)"`.

4. **build123d-mcp** (MCP server `build123d-mcp`): its resources
   `build123d://quickref` and `build123d://selectors` contain examples tested
   against the installed build123d. Tool reference: `toolchain/docs/build123d-mcp-*/llms.md`.
   The workflow skills `b123d-modeling`, `b123d-edit` and `b123d-repair` are installed.

5. **Fasteners, threads, bearings** (bd_warehouse):
   `toolchain/docs/bd_warehouse-*/docs/*.rst` and `examples/`.

6. **Modeling patterns and FDM design rules** (text-to-cad references, MIT):
   `toolchain/third_party/text-to-cad/references/`. `build123d-modeling.md` (selection,
   placement, kernel pitfalls), `positioning.md`, `manufacturing-printing.md`
   (overhangs, walls, holes, fits). Ignore their `cad model ...` commands and
   `from cad import model`: those belong to text-to-cad's own tool, not to this
   repo's `cad` CLI.

7. **Viewers**: `toolchain/docs/ocp_vscode-*/README.md` (show, measure, VS Code
   viewer) and `toolchain/docs/three-cad-viewer-*/` (web viewer, `Data Format.md`).

8. **Only if the offline docs do not answer the question**, search the web. Prefer
   pages for the installed version (the `v<version>` tag on GitHub, or the matching
   docs version), and say which version a web answer applies to.

## Rules

- Never upgrade or reinstall a package to get an API you read about online. Use
  what the installed version offers; propose an upgrade to the owner instead
  (`/cad-toolchain upgrade`).
- If `cad doctor` reports the toolchain out of sync, these docs may not match the
  venv: fix that first (`/cad-toolchain`).
- Do not copy API documentation into other skills or `CLAUDE.md`; point here.
