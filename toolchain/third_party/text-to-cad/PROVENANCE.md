# text-to-cad 0.11.30 references

- Source: https://github.com/earthtojake/text-to-cad at commit `5ee29e3b846ac38c213a012f77926c92edc8de8a`
  (text-to-cad 0.11.30; it pins build123d >=0.13,<0.14)
- License: MIT (LICENSE in this folder)
- Files:
  - `skills/cad/LICENSE` -> `LICENSE`
  - `skills/cad/references/build123d-modeling.md` -> `references/build123d-modeling.md`
  - `skills/cad/references/positioning.md` -> `references/positioning.md`
  - `skills/cad/references/manufacturing-printing.md` -> `references/manufacturing-printing.md`
- Adopted as reference reading only, not as a skill (decisions D-015). Commands such
  as `cad model ...` or `from cad import model` in these files belong to text-to-cad's
  own `cad` tool, not to this repo's `cad` CLI.
- Installed by `cad toolchain skills`. Hashes: `toolchain/toolchain.lock.json`.
