# Strategic Design Brief

## Invocation Authorization

- Exact current user authorization: “前端的设计和产品体验需要你用Claude Code来进行审查并给出重构建议” and “你去搜索并了解一下Codex APP……看看Codex APP的会话聊天界面是什么样的”。
- Authorized project / repository: `D:\Projects\TraceUSB`
- Authorized strategic decision and path scope: read-only product/UX/architecture review of the Codex-like Agent Activity Conversation Surface v1; no file edits, dependency installation, remote actions, or publication.

## User Goal and Expected Decision

- Desired outcome: make the AI Investigation Console feel like a focused ChatGPT/Codex agent conversation for an inexperienced incident-response engineer while preserving TraceUSB's evidence and audit boundaries.
- Why it matters: the current UI has many scattered capability surfaces; users should understand one conversation, its plan, tool activity, command outcome, evidence, artifacts, and approval state without opening many workspaces.
- Decision expected from Claude: recommend the smallest safe architecture and interaction model for Markdown assistant messages plus compact, collapsible activity groups, including responsive and bilingual behavior.

## Execution Context

- Repository root / active worktree: `D:\Projects\TraceUSB`
- Branch: `codex/github-open-source-productization`
- Revision: `d41e0db` (source-readiness docs); previous product commit `7b1eeca` (durable conversation timeline)
- Git status summary: only the current `docs/dev/TASK_PROGRESS.md` and this brief are expected changes; no product files changed yet.
- Related authorized directories outside root: none.

## Repository Context Map

| Path | Purpose | Relevance |
|---|---|---|
| `frontend/src/pages/AIInvestigationConsole.tsx` | Main AI-first console, composer, run polling, drawers and approvals | Primary integration surface |
| `frontend/src/components/AgentConversationTimeline.tsx` | Current durable Turn timeline | Replace plain assistant paragraph with safe Markdown and activity groups |
| `frontend/src/api/client.ts` | Typed AgentChatResponse, plan, tool, evidence, artifact, confirmation and run contracts | Server-authoritative data boundary |
| `frontend/src/i18n/catalog.ts` | zh-CN/en-US message catalog | All new UI must be bilingual; default zh-CN |
| `frontend/src/styles.css` | Console and responsive presentation styles | Activity visual hierarchy and mobile layout |
| `frontend/src/pages/__tests__/ui-state.test.mjs` | deterministic frontend behavior checks | Add focused regression fixtures here or adjacent tests |
| `docs/design/22_P0_STATUS_MATRIX.md` | exact Runtime Registry 42 and verified capability status | Must remain unchanged in semantics |
| `docs/dev/CURRENT_STATE.md`, `docs/dev/ROADMAP.md` | durable development state and next steps | Must record implemented slice and evidence |

## Current Development Breakpoint

- Completed and verified: P1 feature-rich release candidate; AI Investigation Console; exact Runtime Registry 42; Evidence/Audit/Claim/Report/Dossier/Handoff; durable recent-20 timeline; previous UI-state `156 passed`, Vite/build and synthetic packaged smoke passed.
- Current gap: `assistant_message` is rendered as plain `Typography.Paragraph`; Plan/Tool/Command/Evidence/Artifact are summarized mostly in Details Drawer; polling remains the transport; no real-time terminal stream is in scope.
- In progress: bounded strategy and UX review for this slice; implementation has not started.
- Blocked or failing: full backend regression historically times out; no fresh full pass claim. Live MiniMax, physical hosts, SSD handoff, code signing and public release are out of scope.
- Not yet covered: safe Markdown renderer, in-conversation activity grouping, mobile/empty/error/cancel/outcome_unknown visual states for those groups.
- Relevant tests: `npm run test:ui-state`, `npm run build`, `npm run check:bundle`; browser QA is required after implementation.

## Hard Constraints and Existing Decisions

- Preserve server authority, Evidence ID gating, auditability, Claim/Dossier truth boundaries, single-writer behavior and Full-Access Prototype semantics.
- Do not add Runtime Tool 43, LLM calls, database schema, new approval gate, or SSE/App Server migration in this slice.
- Default Chinese (`zh-CN`) with complete `en-US`; keep security terms in English where useful.
- Raw assistant Markdown must be rendered as text/structured nodes only: no raw HTML/script or unsafe URL schemes; do not expose secrets or absolute paths.
- Keep default console simple; deep diagnostics remain available through existing Details/Advanced Workbench drawers.

## Strategic Focus

Assess the interaction model for a Codex-like Thread/Turn/Item surface using existing polling payloads. Recommend how to map Plan, ToolCall, command-like arguments/results, Evidence, Artifact, Blocker and Confirmation into compact, collapsible groups; define safe Markdown scope, visual hierarchy, responsive behavior, empty/loading/error/cancel/outcome_unknown states, and acceptance criteria.

## Request to Claude

Inspect the current repository and return concise Chinese Markdown with file-path evidence. Clearly separate facts, inferences and recommendations. Do not modify files or run state-changing commands. Focus on the smallest implementation that materially improves the product experience without changing backend authority or adding a new Runtime Tool.
