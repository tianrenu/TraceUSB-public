# Runtime Case Evidence Bundle Export v1 implementation plan

1. 为`evidence_bundle.py`补pre-write optional bounds与`EvidenceBundleLimitError`；先写small/limit/hygiene/no-write回归。
2. 在`investigation_tools.py`新增strict-empty `case_evidence_bundle_generate` WRITE_ARTIFACT definition与handler。
3. Tool成功只投影bounded details、exact 3 ArtifactRefs、existing Audit ref、empty Evidence refs；hygiene/limit映射FAILED，其余异常沿用unknown。
4. 更新`TRACEUSB_DOMAIN_MCP_TOOL_ORDER`与registry/protocol/config/build tests，exact 17→18且10-step不变。
5. 补durable success、completed replay、two-new-calls、pre-write rejection、unknown/no-retry与0 fact side effects tests。
6. 在`check_agent_mcp_runtime_bridge.py`增加独立bundle Run；主Run仍保持10 completed Steps。
7. 新增live MiniMax synthetic bundle probe；更新confirmation/batch probes的exact 18-tool assertion。
8. 让portable Runtime chat fake flow覆盖bundle Tool与3 ArtifactRefs，不删除既有API bundle smoke。
9. 更新03/11/12/20/22/25、CURRENT_STATE、ROADMAP与TASK_PROGRESS。
10. 运行focused/full/UI/build/docs/compile/diff/secret、pinned/live/packaged、clean embedded portable、strict manifest/hygiene/source hash并独立提交。

边界：不复制Raw Evidence bytes，不新增bundle list UI/API，不做split/incremental/cleanup，不增加approval gate，不改变10-step，不扩大真实SSD/cross-host与M6声明。
