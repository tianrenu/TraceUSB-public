# Third-Party Notices and Audit Status

This file describes the current source-only attribution boundary. It is an
engineering inventory, not legal advice and not a declaration that the full
third-party license audit is complete.

## OpenAI Codex-derived Runtime

TraceUSB contains integration code and patches for a modified Runtime component
derived from:

- Project: OpenAI Codex
- Upstream: <https://github.com/openai/codex>
- Pinned commit: `b24aa20107f365a1d0f06de9e0b28df5c516c7dd`
- License: Apache License 2.0

The source-only repository does not vendor the upstream Codex `.rs` source
tree. It tracks the pinned source lock and TraceUSB modification patch:

- `runtime/agent/codex-source.lock.json`
- `runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch`
- `NOTICE`

Any later binary distribution must also retain the applicable upstream LICENSE,
NOTICE, modification notice, component provenance, exact source lock and build
evidence.

The upstream Codex NOTICE includes Ratatui-derived code under the MIT license;
the attribution is retained in the root `NOTICE`.

## cargo-xwin build support

The repository tracks:

- `runtime/agent/licenses/cargo-xwin-0.23.0-LICENSE`
- `runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch`

These files support the reproducible Runtime build/provenance path. A public
binary remains outside the first source-only release and requires an independent
binary license/provenance Gate.

## Python and npm dependencies

Declared Python dependencies are in:

- `backend/pyproject.toml`
- `packaging/requirements-runtime.txt`
- `packaging/requirements-build.txt`

Resolved npm dependency metadata is in:

- `frontend/package-lock.json`

`scripts/audit_open_source_readiness.py` inventories these dependencies and npm
license metadata. Package metadata alone does not prove license compatibility,
source availability, NOTICE obligations, or the license set of a future
PyInstaller/portable binary.

Before repository visibility changes, maintainers must manually review the
resolved Python and npm dependency set. Before any binary release, maintainers
must repeat the audit against the exact packaged artifact and its transitive
components.

The source-only manual review workflow is defined by:

- `docs/design/33_THIRD_PARTY_REVIEW_PACK_V1.md`
- `docs/operator/THIRD_PARTY_REVIEW_PACK_RUNBOOK.md`
- `scripts/capture_python_dependency_review.py`
- `scripts/build_third_party_review_pack.py`

The generated pack is private engineering evidence. A structurally complete
pack remains `manual_review_required`; it does not automatically approve a
license, satisfy a NOTICE obligation, or establish binary redistribution
readiness.

The Wave D4 engineering review of the current source candidate produced a
fresh Windows CPython 3.11 resolver snapshot with 45 third-party Python
components. Exact wheel metadata and declared license files were hash-checked
in private review evidence. The resolved declarations are predominantly MIT,
BSD, Apache-2.0 and PSF-family terms, with the following boundaries requiring
special attention:

- `certifi`: MPL-2.0.
- `numpy`: BSD-3-Clause plus bundled 0BSD, MIT, Zlib and CC0-1.0 components.
- `packaging`: Apache-2.0 OR BSD-2-Clause.
- `greenlet`: MIT AND PSF-2.0.
- `pyinstaller`: GPL-2.0-or-later with its documented bootloader exception;
  it is a build-only dependency for the future binary Gate.
- `pyinstaller-hooks-contrib`: GPL-2.0-or-later standard hooks and
  Apache-2.0 runtime hooks; it is also part of the future binary Gate.

The current npm lock contains 157 components with license metadata:

| License metadata | Components |
|---|---:|
| MIT | 139 |
| ISC | 13 |
| Apache-2.0 | 2 |
| BSD-3-Clause | 2 |
| CC-BY-4.0 | 1 |

Notable direct frontend dependencies are `antd` and `@ant-design/icons`
(MIT), React / React DOM (MIT), Vite and `@vitejs/plugin-react` (MIT),
`@xyflow/react` (MIT), and TypeScript (Apache-2.0). The CC-BY-4.0 component
is `caniuse-lite`; attribution remains required for any distribution that
contains its licensed browser-support data.

This review does not convert ranged Python requirements into a hash-locked
dependency set. The npm lock also currently has components without registry
integrity metadata. Those supply-chain limitations remain visible in the
private review pack and must be reassessed when dependency files change.

## Assets and generated artifacts

The first public release is source-only. `dist/`, unsigned executable, portable
ZIP, Case, logs, local configuration, authentication/session state and generated
release artifacts are not part of the public source tree.

The current tracked media inventory consists of five JPEG product screenshots
under `docs/assets/portfolio/`. They were generated from the TraceUSB UI and the
repository-owned `multi-hop-trace-001` synthetic fixture. Their per-file
provenance, SHA256, locale, dimensions and capture boundaries are recorded in:

- `docs/assets/portfolio/manifest.json`
- `docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md`

The screenshots contain no external photo, illustration, logo or bundled font
file. The TraceUSB mark is rendered by project CSS around
`RadarChartOutlined` from `@ant-design/icons` (MIT). The UI uses system font
fallbacks such as Cascadia Code and Consolas; no font binary is redistributed
by the repository. JPEG metadata contains only baseline JFIF fields and no EXIF
entries.

Wave D4 has completed the engineering inventory and asset-origin review, but
the source visibility Gate remains `manual_review_required` until an authorized
human reviewer completes the private deterministic Manual Review Ledger. Any
future screenshot, GIF, icon, font, report template or other media asset must
repeat the same provenance and license review before being committed.
