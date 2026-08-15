# Runtime Staged Attachment Import v1 Implementation Plan

## Task 1: Schema 与 staging service/API

**Status:** done

新增 V3 migration、`StagedAttachmentRecord`、streamed stage/list service 与 `/api/agent/attachments` POST/GET；覆盖 path/hash/size/audit mirror。

## Task 2: Evidence import serialization

**Status:** done

为标准 Evidence import 入口增加 Case-scoped process lock，证明不同附件/API 并发 Evidence ID 不冲突。

## Task 3: Runtime list/import Tools

**Status:** done

实现 server-bound claim、integrity validation、adoption/unknown、Evidence Gate 与 exact 12-tool boundary。

## Task 4: AI Console attachment UX

**Status:** done

增加 staged upload、状态 chips 与“尚未成为 Evidence”提示，不改变 Log Import 即时导入。

## Task 5: Verification 与治理

**Status:** done

执行 focused/full/frontend/pinned/live/portable/docs/static/secret Gates，更新状态文档并独立提交。
