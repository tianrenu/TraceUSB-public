# 46_AI_INVESTIGATION_CONSOLE_UX_UI_V2.md

## 1. 定位

`AI Investigation Console UX/UI v2`把现有“能调用功能的长页面原型”升级为面向安全
服务现场应急人员的调查工作台。它不是另做一个营销首页，也不是给现有按钮换颜色：
默认视线必须落在**当前案件、AI调查进展、Evidence语义、阻塞项和需要人工决定的动作**
上。

本切片不改变Backend authority、Runtime Tool、Evidence Gate、5A策略、Case路径或
portable边界。视觉层不能把advisory、hypothesis、workflow state或negative
observation伪装成confirmed fact。

## 2. 公开参考研究矩阵

以下页面只用于研究公开交互模式，不复制品牌、素材、图标组合或专有页面：

| 参考 | 公开页面 | 可借鉴模式 | 明确不复制 |
|---|---|---|---|
| Grafana | <https://grafana.com/> / public play environment | 折叠侧栏、breadcrumb/search、dense dashboard、状态层级、observability与AI入口统一 | 品牌橙色、面板布局和Grafana专有组件 |
| Langfuse | <https://langfuse.com/> | Trace层级、Tool invocation可观测、tab式feature navigation、现代深色信息层 | 品牌视觉和Trace数据模型 |
| Elastic Security | <https://www.elastic.co/security> | “AI执行、分析员判断/验证/批准”、统一调查上下文、AI决策可见性 | Elastic品牌、营销文案和Kibana布局 |
| Tines | <https://www.tines.com/> | Cases + Workbench + Storyboard分工；Human-led / deterministic / agentic三类工作语义；Case metrics与commentary并置 | Storyboard编辑器和产品素材 |
| Microsoft Security Copilot | <https://www.microsoft.com/en-us/security/business/ai-machine-learning/microsoft-security-copilot> | AI嵌入日常调查工作流、summary→insight→guidance、agents/skills按任务呈现 | Microsoft品牌、Copilot视觉和具体promptbook |

研究结论：

1. TraceUSB默认页必须是**Case-bound investigation workspace**，不是所有页面纵向堆叠。
2. AI输出要像可审计Run，而不是普通聊天气泡：Plan、Tool、Evidence、Blocker、
   Approval和Outcome必须分层。
3. Human decision、deterministic Tool和Agentic reasoning在视觉上不能混为同一状态。
4. 暗色外壳可以提供安全调查辨识度，但证据正文保持高对比中性色；不做满屏霓虹。
5. 侧栏负责产品信息架构，顶部负责current Case / runtime / language等全局上下文，
   页面内部不重复堆叠同类说明。

## 3. 用户场景

第一用户：安全服务公司的现场应急人员。

核心路径：

```text
确认当前Case与运行边界
  → 用中文或英文描述调查目标
  → 观察Run / Tool / Evidence进展
  → 处理Blocker、Confirmation或High-risk Approval
  → 检查Evidence-backed conclusion
  → 导出报告与处置建议
```

### 3.1 Conversation Attachment Intake UX v1（2026-08-23）

“添加材料”必须达到对话产品的基础预期：按钮多选、剪贴板截图/文件粘贴与 Drag & Drop 都进入同一
current-Case queue；用户不需要先打开 Log Import，也不需要理解内部 staged handle。普通文本粘贴保持
原样，上传不会自动发送 Turn 或把 bytes 直接交给 provider。队列必须有独立的等待、上传、失败反馈，
并在 pending 时阻止 Send，避免 AI 在材料尚未可见时开始规划。

ZIP 是必须暴露给用户的真实语义分歧，而不是实现细节：安全清单、Evidence Bundle、YARA Ruleset
三选一；默认选项只有在用户确认后才生效。移动端必须保持按钮、状态 chip、错误恢复文案和 Modal
无横向溢出，zh-CN/en-US 与 screen-reader live region 同步覆盖。

高频状态：

- 新案件无Turn；
- Run active / recovering；
- Tool成功、失败、unknown；
- staged attachment尚未成为Evidence；
- hypothesis / advisory；
- Evidence-backed confirmed fact；
- blocker等待现场材料；
- confirmation等待人工方向；
- 5A high-risk action等待逐项批准；
- terminal Run degraded或artifact/hash authority冲突。

## 4. 信息架构

### 4.1 全局Shell

- 左侧：产品标识、核心调查导航、分析/证据/执行/交付分组。
- 顶部：current Case、Runtime profile、Evidence boundary、语言切换。
- 主区：一次只突出一个工作面；现有页面继续作为Inspector。
- 桌面优先，支持常见`1366×768`、`1440×900`、`1920×1080`；窄屏降级但不承诺
  移动端现场操作。

### 4.2 Console

- `Investigation header`：案件、策略、advisory边界、pending counts。
- `Conversation / Run stream`：当前目标、Plan、Tool Calls、Evidence/Artifact refs。
- `Action rail`：Attachments、Confirmations、Approvals、Blockers。
- `Composer`：调查输入、附件入口、明确发送状态。
- `Inspector`：选中Turn的Evidence、Artifact、Audit/metadata。

## 5. 视觉语义

| 语义 | 视觉角色 | 约束 |
|---|---|---|
| Confirmed fact | 绿色/实线/盾牌 | 必须有Evidence refs |
| Evidence | 青色/蓝绿色/chip | 展示Evidence ID，不代表结论 |
| Hypothesis / advisory | 紫色/虚线 | 明示not confirmed |
| Blocker | 琥珀色 | 展示required input与下一动作 |
| Approval / confirmation | 金色 | workflow/security state，不是Evidence |
| Failure | 红色 | 不与`outcome_unknown`合并 |
| `outcome_unknown` | 橙色/警告纹理 | 明示需人工核验，不自动重试 |
| Neutral runtime metadata | slate/gray | 不抢占调查结论层级 |

## 6. Design tokens

- 背景：`#07111f` shell、`#0b1628` sider、`#f4f7fb` content。
- 主色：`#2f6df6`；Evidence：`#0891b2`；Confirmed：`#168f5b`；
  Advisory：`#7257d9`；Blocker：`#c67a00`；Danger：`#c63c3c`。
- Radius：control 8、panel 12、hero 16。
- Shadow：只用于层级，不用于每个小卡片。
- 字体：系统UI字体；ID/path/hash使用`Cascadia Code` / `Consolas`。
- 动效：150–220ms；遵守`prefers-reduced-motion`。

## 7. 双语契约

1. locale仅允许`zh-CN | en-US`，默认`zh-CN`。
2. 持久化键固定为`traceusb.locale`。
3. missing、unknown、corrupt localStorage值确定性回退`zh-CN`。
4. catalog以stable key为唯一入口；新UI功能必须同一commit补齐中英文。
5. 不翻译Evidence ID、Tool name、API、path、hash、security terms；解释文本翻译。
6. Ant Design locale随产品locale同步。
7. 双语都验证空状态、长错误、按钮、Tool Card、Approval与1366px宽度溢出。

## 8. 分阶段实施

### Wave A：Foundation

- typed i18n catalog / provider / persistence / fail-safe fallback；
- global shell、navigation、language switch、design tokens；
- Console首屏header / composer /核心状态双语化；
- source contract、TypeScript build和browser visual smoke。

状态：2026-07-27完成。

### Wave B：Console workbench

- Run stream、Turn inspector、Action rail重新排布；
- Evidence/Hypothesis/Confirmed/Blocker/Approval/outcome_unknown完整视觉语义；
- 中英文Console所有copy进入catalog。

状态：2026-07-27完成。Console源文件不再保留CJK用户可见硬编码；Tool name、
Evidence ID、status、path、hash等数据值保持原文。

### Wave C：Inspectors

- Notebook、Evidence、Graph、Command、Report、Settings逐页迁移catalog；
- 页面级overflow / empty / error / loading visual regression。

状态：2026-07-27完成Wave C；以下保留各小面的验证历史。Wave C1的Evidence、Graph、
Report、Settings与`InvestigationGraph`，以及Wave C2的
`InvestigationNotebook`、`CommandCenter`、`CommandOutput`和
`ArtifactViewerDrawer`均已迁移typed catalog；上述source的CJK用户可见硬编码
计数为0。UI-state=`116 passed`、production build通过；中文/英文`1280×720`
Notebook与Command真实浏览器检查无页面级水平溢出，中文切回并刷新后保持。
截图位于`logs/release_checkpoints/ui-v2-wave-c2/`。development console仍有两个
既有Ant Design warning：未连接的`useForm` instance和deprecated
`InputNumber addonBefore`，未误报为0 warning。

本状态只证明Wave C2 Notebook / Command小面完成。Dashboard、Scenario Import、
Evidence Import / Field Mapping、NAT Trace、Recommendations等页面尚未完成catalog
迁移和双语browser QA，因此不能声明全产品双语完成。

2026-07-27 Wave C3进一步完成Dashboard、NAT Trace与Recommendations：页面copy
进入typed catalog，相关source的CJK用户可见硬编码计数为0；Recommendations默认
Focus会在未被用户编辑时随locale切换。全局侧栏active section从容易被长页面
IntersectionObserver误判的实现改为基于160px activation line的
`requestAnimationFrame`节流滚动定位，菜单高亮与实际工作区保持一致。

Wave C3的UI-state=`117 passed`、production build通过；中英文`1280×720`三页均
满足`scrollWidth=1265 <= innerWidth=1280`，截图位于
`logs/release_checkpoints/ui-v2-wave-c3/`。development console仍有两个既有
Ant Design warning，未误报为0 warning。Scenario Import、Evidence Import /
Field Mapping与Cloud Evidence Egress仍待迁移，因此全产品双语仍未完成。

2026-07-27 Wave C4完成Scenario Import、Evidence Import / Field Mapping与Cloud
Evidence Egress迁移。四个surface的heading、action、validation、toast、
loading/empty/error、Golden Verification、raw Evidence boundary、Mapping derived
artifact语义与case-authorized Egress boundary进入typed catalog；Cloud Evidence
category label与日期格式随locale切换。`frontend/src`非catalog的`.ts/.tsx`已通过
CJK用户可见硬编码全树检查。

Wave C4的UI-state=`118 passed`、production build通过；中文/英文`1280×720`的
Scenario、Import、Mapping和Egress均满足`scrollWidth=1265 <= innerWidth=1280`，
截图位于`logs/release_checkpoints/ui-v2-wave-c4/`。中文切回并刷新后
`document.documentElement.lang=zh-CN`。development console仍只有两个既有
Ant Design warning，未误报为0 warning。

至此Wave C inspector迁移完成。这里的“完成”只表示当前Frontend产品surface已具备
中文默认、英文切换、typed catalog与页面级overflow证据；stable Tool name、
Evidence ID、path、hash、status和security terms仍按双语契约保留原文。它不表示
Wave D portfolio polish、accessibility、keyboard、contrast、reduced-motion或公开
素材许可证检查已经完成。

### Wave D：Portfolio polish

- synthetic Golden Scenario截图/GIF；
- accessibility、keyboard、contrast、reduced-motion；
- 公开素材/字体/图标许可证检查。

状态：2026-07-27完成Wave D1 accessibility / keyboard shell小面。全局Shell新增
双语Skip link、唯一`main`与命名`nav` landmark、语言控件group语义和高可见
`:focus-visible`；section navigation会把焦点交给目标section，并在
`prefers-reduced-motion: reduce`时使用`auto`而不是显式smooth scroll。
Console内部原嵌套`main`已改为命名`section`。

D1验证：UI-state=`119 passed`、production build通过。中文`1366×768`与英文
`1440×900`Browser QA均只有一个`main`、一个命名`nav`，section navigation后目标
section获得焦点，且`scrollWidth <= innerWidth`。英文状态验证HTML `lang=en-US`、
Skip link与landmark accessible name同步切换；截图位于
`logs/release_checkpoints/ui-v2-wave-d1/`。当前Browser自动化键盘事件注入未作为
独立真实Tab序列证据，因此D1结论只覆盖实现、source contract与可见交互目标验证，
不扩大为WCAG审计或辅助技术认证。

Wave D2 contrast/responsive随后完成；D3 synthetic portfolio capture与D4
asset/license review当时仍未完成。

2026-07-27完成Wave D2 essential contrast / responsive / state小面。deterministic
contrast contract覆盖panel上的primary text、muted text、primary action及其inverse，
以及dark shell的group title与hero body，normal-text阈值为`4.5:1`。审计发现sidebar
group title约`3.47:1`，将alpha从`0.62`提高到`0.82`后达到阈值；semantic confirmed、
advisory、blocker、approval除颜色外仍保留独立class/border，`outcome_unknown`保留
striped pattern。

D2同时修复Console validation error的locale状态：input-required不再存储切换前的
已翻译字符串，而是在render时按current locale解析。Browser QA验证中文错误切英文、
英文错误切中文后不会残留另一语言。中文/英文`1366×768`与英文`1440×900`的Console
empty/error/approval rail均无页面级水平溢出；`1440×900`保持two-column workbench与
sticky Action Rail。UI-state=`120 passed`、production build通过。截图位于
`logs/release_checkpoints/ui-v2-wave-d2/`。

本结果是essential pair的deterministic audit和选定状态面QA，不等同完整WCAG、
axe、screen-reader或所有Ant Design组合状态认证。

2026-07-27完成Wave D3 synthetic portfolio capture。仓库新增5张由本地真实UI与
repository-owned `multi-hop-trace-001` fixture生成的中英文JPEG，覆盖AI Console、
Investigation Notebook、Evidence Search、Evidence Traceability与NAT Trace preview。
截图Case固定为`CASE-20260727-portfolio / Synthetic Lab`，网络标识只使用RFC 5737
文档地址与RFC 1918私网地址；捕获期间未调用云端LLM、未执行Command或高风险动作，
NAT Trace只执行preview，未写Graph或Task。

`docs/assets/portfolio/manifest.json`记录commit、locale、actual raster、capture state、
SHA256与人工视觉检查；`scripts/check_portfolio_assets.py`验证JPEG payload、尺寸、
bytes、hash、路径边界和manifest完整性。README只展示代表性截图，完整解释与不能扩大
的产品声明位于`docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md`。本结果证明可审计的
synthetic portfolio surface，不证明真实客户Evidence、physical cross-host、
code signing、完整WCAG或repository已经获准公开。

2026-07-27完成Wave D4 engineering asset/license review。fresh private resolver与
sanitized Third-Party Review Pack识别45个Python component、157个npm component和
5个tracked asset，结构blocker为0；Python exact wheel license declaration/file、
npm license class与direct dependency license file、Codex patch-only source hash、
cargo-xwin MIT attribution均完成工程核对。`caniuse-lite`的CC-BY-4.0 attribution、
PyInstaller GPL-2.0-or-later with bootloader exception和future binary boundary已经
显式写入`THIRD_PARTY_NOTICES.md`。

截图资产确认由TraceUSB UI与repository-owned fixture生成；品牌图形使用
`@ant-design/icons`的MIT `RadarChartOutlined`，没有外部照片/插图/品牌logo或font
binary。5张JPEG均无EXIF，只含baseline JFIF metadata。manifest状态更新为
`wave_d4_engineering_review_complete_human_attestation_pending`，明确工程清单已
完成但authorized human Manual Review Ledger仍未完成。因此Wave D4可以声明
Portfolio资产/依赖工程复核完成，不能声明法律意见、第三方许可证最终签字、
visibility-ready或binary-ready。

2026-07-28完成Wave D5 frontend runtime/build hygiene。真实development console
先复现unconnected `useForm`与deprecated `InputNumber addonBefore`两个既有warning，
再分别以Import Tab Pane `forceRender`和accessible `Space.Compact`修复；fresh中文/
英文Tab的console均为`0 warn / 0 error`。Vite从约`1,734.66 kB`单JS chunk改为8个
deterministic vendor/application chunks，最大chunk为`479,309 bytes`；构建不再输出
large-chunk、circular-chunk或empty-chunk warning，且没有设置
`chunkSizeWarningLimit`。

`frontend/scripts/check-bundle.mjs`对source build或portable copied assets执行
500,000-byte hard Gate并验证required vendor groups。UI-state=`123 passed`；
中文`1366×768`、英文`1366×768`与中文刷新后`1440×900`均无页面级水平溢出，
production preview正确加载7个modulepreload vendor chunks与application entry。
轻量portable source package build复验同一chunk inventory；它不等同embedded
runtime/full smoke/release checkpoint，也不改变Backend、Runtime、Tool、Evidence/
Audit authority、5A、Case路径或开源external Gate。

## 9. Wave A验收

- fresh profile默认中文；
-切换英文后刷新仍为英文；
-未知locale值回退中文；
-导航、全局状态、Console首屏无硬编码业务copy；
-`npm run test:ui-state`与`npm run build`通过；
-真实浏览器在`1366×768`和`1440×900`检查无横向溢出；
-不改变任何Backend/Runtime/Tool/Evidence/Approval语义。

## 10. Wave B验收

- Console重排为Run stream主列与Turn inspector / Action rail侧列；
- Approval、Confirmation、Attachment错误与空状态留在对应authority surface；
- Confirmed、Evidence、Advisory、Blocker、Approval和`outcome_unknown`具有独立
  border/status语义；`outcome_unknown`不与普通failure合并；
- Console action、error、empty、Modal、Runtime、Tool Card、Approval与Confirmation
  文案全部进入typed catalog；
- `AIInvestigationConsole.tsx` source contract禁止CJK用户可见硬编码；
- UI-state=`115 passed`，production build通过；
- 中文`1366×768`与英文`1440×900`真实浏览器检查无水平溢出，英文刷新后保持；
- 未改Backend、Runtime、Tool Registry、Evidence authority、5A状态机或portable。
