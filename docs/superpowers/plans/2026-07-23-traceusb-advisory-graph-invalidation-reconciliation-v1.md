# Advisory Graph invalidation reconciliation v1 implementation plan

1. 新增 advisory reconciler 与组合入口。
2. 补 authority、tamper、shared Evidence、collision、mirror repair tests。
3. 切换 sync/async Runtime post-turn默认 callback并补 integration contract tests。
4. 更新 Graph/Agent/status/current/roadmap治理文档。
5. 运行 focused、backend full、docs/compile/diff/secret Gates。
6. 本切片不改变 14-tool manifest、10-step budget、frontend 或 portable payload；若 backend source进入 portable package，最终重建并 smoke。
