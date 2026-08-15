# TraceUSB 产品界面与调查闭环

本页展示 TraceUSB 当前 `AI Investigation Console UX/UI v2` 的真实本地界面。
所有截图都来自仓库内置 `multi-hop-trace-001` synthetic fixture，不包含真实客户
材料、API Key、个人绝对路径或真实调查结论。

截图对应的 Case 为：

```text
CASE-20260727-portfolio
Case name: TraceUSB Portfolio Investigation
Customer: Synthetic Lab
```

网络标识只使用 RFC 5737 文档地址和 RFC 1918 私网地址。截图生成期间未调用云端
LLM、未执行 Command、未执行高风险动作；仅在本地加载 synthetic scenario、选择
Active Case，并运行只读 Evidence Search、Traceability 和 NAT Trace preview。

## 1. AI 调查主控

![TraceUSB 中文 AI 调查主控](../assets/portfolio/console-zh-1425x891.jpg)

默认入口不是普通 Dashboard，也不是按钮集合。操作员描述调查目标后，Runtime 负责
durable Run，确定性 Tool 负责执行，Evidence、Blocker、Confirmation 和 Approval
分别进入可审计的状态面。

当前默认仍是 `prototype_full_access`。截图中的 Evidence Gate 表示 AI narrative
不能直接成为 confirmed fact，不表示商业版 RBAC、签名发布或真实客户主机验证已经
完成。

## 2. 调查笔记与人在环阻塞恢复

![TraceUSB 中文 Investigation Notebook](../assets/portfolio/notebook-zh-1425x891.jpg)

Notebook 只读聚合 Case、Task、Evidence、Timeline 和 AI Context。示例中系统同时
展示：

- 需要客户补充 NAT 日志的 blocker；
- 可以并行推进的 Windows Persistence Triage Task；
- `advisory / not confirmed` 语义；
- 关联的 Task ID 与 Evidence ID。

它不会为了“给出一个答案”而把证据缺口改写为历史事件归因。

## 3. Evidence 检索

![TraceUSB English Evidence Search](../assets/portfolio/evidence-search-en-1425x891.jpg)

英文界面中的 Evidence Search 对 RFC 5737 IOC `203.0.113.23` 做 bounded、只读
检索。结果展示扫描覆盖、跳过原因、Evidence ID、portable relative path、SHA256
和 raw snippet。Search match 只是定位线索，不是 confirmed fact。

## 4. Evidence Traceability

![TraceUSB English Traceability Inspector](../assets/portfolio/traceability-en-1440x900.jpg)

Traceability Inspector 从 Evidence authority 出发，展示其 Graph edge 与 Audit
linkage，并把 Confirmed Facts、Hypotheses 和 deterministic explanation 分开。
没有 Evidence ID、SHA256 和持久化关系的自由 narrative 不会被该面板升级为事实。

## 5. NAT Trace 只读预览

![TraceUSB English NAT Trace Preview](../assets/portfolio/nat-trace-en-1425x891.jpg)

NAT Trace 将 boundary firewall、router NAT 和 DHCP inventory Evidence 按 tuple、
protocol 与时间窗关联。截图展示一条 high-confidence synthetic match，同时明确：

- `preview`；
- `0 blockers`；
- `Commit Status: not written`；
- Evidence ID 列表。

也就是说，分析结果和持久化写入是两个不同步骤，预览不会悄悄写入 Graph 或 Task。

## 真实性边界

这些截图能够证明：

- 当前前端具备 `zh-CN` / `en-US` 双语产品界面，默认中文；
- AI 主控、Evidence、Blocker、Traceability 与 deterministic analyzer 已有统一
  产品工作台；
- synthetic Case 能形成可追溯、可恢复、不会伪造归因的调查演示链。

这些截图不能证明：

- 不同物理 Windows 主机 cross-host 已验证；
- 真实客户 Evidence、真实客户 EVTX 或真实客户主机高风险动作已验证；
- code signing、SmartScreen publisher 或公开 Windows binary 已完成；
- 完整 WCAG、screen reader 或法律可采性认证已完成；
- repository 已获准切换为 public。

逐文件 capture time、locale、raster size、SHA256 和 provenance 见
[`manifest.json`](../assets/portfolio/manifest.json)。第三方素材与 dependency
工程清单见
[`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md)。Wave D4已核对截图来源、
Ant Design图标与系统字体边界，但authorized human Manual Review Ledger仍待完成；
因此本页不表示repository已经visibility-ready。
