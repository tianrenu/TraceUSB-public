# 61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md：Runtime Image OCR Analyze Tool v1

## 1. 决策

TraceUSB 增加 canonical `image_file` Evidence source type 与 exact 第 40 个
Runtime Tool：

```text
image_ocr_analyze
```

该 Tool 对一个显式 current-Case PNG / JPEG Evidence 调用 Windows 10 / Windows 11
内置 `Windows.Media.Ocr`，返回 bounded 识别文本、line / word region、recognizer
language、Coverage 和 OCR-derived IOC candidates。

v1 是离线、read-only、Evidence-scoped 的调查辅助能力。OCR 文本、region、IOC
candidate、0 hit 和“识别成功”均不是图像原始事实、恶意性、主机感染或事件归因。
识别结果可能发生漏字、错字、字符替换、断行和区域偏移；操作员和模型必须回看原始
Evidence。

## 2. 为什么选择 Windows Media OCR

基础 OCR 是 Tool Capability Matrix 中尚未覆盖的 core / P1 能力，直接服务设备后台、
杀软、命令窗口、通联记录和现场照片等常见截图。v1 先采用 Windows 内置引擎，而不是
立即携带 Tesseract / PaddleOCR：

1. 不新增第三方 binary、traineddata、模型下载、许可证或目标机预安装条件；
2. 可在断网 Windows 10 / Windows 11 主机使用当前用户已安装的 OCR language；
3. 原生 API 返回 word bounding rectangle，可形成可追溯区域引用；
4. 模型只提交 Evidence ID，不能提交 path、language、script、decoder 或任意参数；
5. 后续仍可把固定 `chi_sim+eng` Tesseract 和高精度 PaddleOCR 作为独立 optional
   Tool Pack，不改变本 Tool 的 Evidence / Coverage / no-fact 契约。

Windows Media OCR 的识别能力取决于当前 Windows 主机和当前用户已安装的 language
capability。v1 不自动安装、下载或切换 language pack。

## 3. 输入与 Evidence authority

模型只允许提交：

```json
{
  "evidence_id": "EV-..."
}
```

服务端必须验证：

1. Evidence 属于 current Case；
2. `source_type=image_file`；
3. canonical stored path 位于 current `TRACEUSB_HOME/cases`；
4. opened handle 是 private regular file，不是 symlink / junction / reparse alias；
5. recorded size 与 SHA256 和完整文件一致；
6. size 在 `1..32 MiB`；
7. 文件 magic 是 PNG 或 JPEG；
8. header 中的 width / height 均为正数、每边不超过 `10000`，总像素不超过
   `40,000,000`；
9. OCR 完成后同一 handle 的 size / SHA256 仍与执行前一致，且 path 在执行期间不能
   被删除替换。

模型不得提交 path、filename、language、decoder、PowerShell、script、timeout、
dimension、region、OCR option 或网络参数。

## 4. `image_file` Import contract

`image_file` import 不经过 UTF-8 text loader，也不在导入阶段调用 OCR。Import preview
只返回：

* `format=png|jpeg|binary`；
* `binary=true`；
* byte size；
* bounded leading magic hex；
* 可安全读取时返回 header width / height；
* 明确提示“尚未 OCR、尚未形成事实或 IOC 结论”。

Import 阶段不从 image bytes 自动填充 `ioc_summary`，不创建 Graph / Claim / Task，
也不把文件扩展名当作格式 authority。`image_file`、`file_sample`、`archive_file` 和
`packet_capture` 都不能通过 Paste Text 创建。

不受支持或损坏的图片仍可作为原始 Evidence 保全，但 `image_ocr_analyze` 必须返回
controlled failure，不能降级为 completed 0-text。

## 5. Server-owned fixed engine

### 5.1 固定 PowerShell 5.1 / WinRT bridge

Backend 在 scratch 中写入仓库固定的 PowerShell 5.1 脚本，并在执行前后复核 literal
SHA256。固定 invocation：

```text
%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe
-NoLogo
-NoProfile
-NonInteractive
-ExecutionPolicy Bypass
-File <server-owned-script>
-TargetPath <server-resolved-current-Case-image>
```

脚本只使用：

```text
Windows.Storage.StorageFile
Windows.Graphics.Imaging.BitmapDecoder
Windows.Graphics.Imaging.SoftwareBitmap
Windows.Media.Ocr.OcrEngine
```

`TargetPath` 通过独立 argv 传递，不拼进 PowerShell source。脚本固定调用
`TryCreateFromUserProfileLanguages()`；不接受模型指定 language，也不调用网络或安装
能力。

### 5.2 Process / resource boundary

1. 只解析 `%SystemRoot%` 下 canonical `powershell.exe`；
2. minimal child environment 排除 MiniMax / API / MCP / system secrets；
3. `TEMP/TMP` 固定到 `TRACEUSB_HOME/_rt/image-ocr/<opaque-id>`；
4. timeout 固定 `45` 秒；
5. 使用 existing kill-on-close Windows Job Object；cancel / timeout 终止整个子进程树；
6. stdout / stderr 各最多接受 `4 MiB`；
7. engine 最多返回 `100` lines、`2000` words、每 line 最多 `100` words；
8. full recognized text 最多返回 `64,000` characters，line text 最多 `2,000`，
   word text 最多 `512`；
9. scratch 在 finally 清理，不把 decoder cache、script、raw output 或 host path
   写入 Case。

该 Tool manifest 登记：

```text
category = command
executes_command = true
writes_case_db = false
writes_files = false
writes_audit = false
```

`writes_files=false` 指无 durable Case / Artifact 写入；临时 scratch 在同一调用
finally 清理。Durable Runtime ToolCall / ToolOutcome 是本次分析的审计和 replay
authority。

## 6. Strict engine schema

PowerShell 只输出一个 UTF-8 JSON object：

```text
traceusb.image_ocr_engine.v1
```

固定 engine status：

```text
completed
engine_unavailable
language_unavailable
decode_failed
resource_limit
recognize_failed
```

预期 capability / decode failure 只返回固定 `error_code`，不返回 localized exception、
stack、path 或 partial OCR text。Parser 必须拒绝：

* duplicate JSON key；
* 非 object root；
* 缺失或额外字段；
* 非法 schema / engine / status / error-code combination；
* 非 UTC timestamp、非法 PowerShell version 或 language tag；
* format / dimension / pixel 与 Python preflight 不一致；
* 非 finite、负数或越过 image bounds 的 rectangle；
* line / word index、count、text 或 truncation 矛盾；
* 超出 line / word / text / JSON output 上限；
* raw path、script、exception 或未知 metadata。

`completed` 输出包含：

* selected recognizer language 和 bounded available language tags；
* PNG / JPEG width、height、pixel count；
* nullable text angle；
* bounded recognized text；
* line index、line text、line union region；
* word index、word text和 bounding rectangle；
* total / returned line、word、text counts 与 truncation flags。

## 7. Model-visible ToolOutcome

成功完成 OCR 时返回 `completed`。没有识别到文本也是 `completed`，但必须保留
`text_observed=false` 和 Coverage。缺少 host OCR engine 或已安装 recognizer language
返回 `blocked`；format、integrity、decode、resource、process 或 parser 问题返回
`failed`；cancel / timeout 分别返回 `cancelled` / `timed_out`。

`details` 至少包含：

```text
content_type = image_ocr_analysis
schema_version = traceusb.image_ocr_analysis.v1
requested_evidence_ids
consumed_evidence_ids
source
engine
image
text_chunks
text_character_count
returned_text_character_count
text_truncated
text_angle_degrees
line_count
returned_line_count
lines_truncated
word_count
returned_word_count
words_truncated
lines
ioc_candidates
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
host_infection_confirmed = false
incident_attribution = false
external_lookup_performed = false
network_used = false
raw_image_not_returned = true
host_path_not_returned = true
ocr_text_is_not_original_image_fact = true
ioc_candidates_are_ocr_derived = true
```

Model projection 把 recognized text 切为最多 `32` 个、每个最多 `2000` characters 的
`text_chunks`，避免突破 stable MCP 单 string / list bound。每个 IOC candidate 至少
包含 `kind`、`value`、`line_index` 和该 line 的 bounded region；最多返回 `100` 个，
按 line、kind、value 确定性排序。

IOC candidate 使用 existing deterministic IOC extractor 从 OCR line text 产生。它只
说明“识别文本中出现类似 IOC 的字符串”，不代表原图一定包含该精确字符串，也不代表
reputation、恶意性或事件关联。v1 不自动写入 Evidence `ioc_summary`，也不自动调用
`ioc_candidate_promote`。

不得向模型返回 absolute path、PowerShell source / invocation、stdout / stderr、raw
image bytes、decoder object、localized exception 或 secret。

## 8. Coverage / truthfulness

Coverage 明确记录：

* source Evidence size / SHA256 在执行前后均验证；
* fixed Windows Media OCR 与 current recognizer language；
* PNG / JPEG、byte、dimension 和 pixel scope；
* line / word / text return bounds和是否截断；
* raw image未返回、未联网、未自动安装 language/model；
* no deskew、no denoise、no layout/table reconstruction、no handwriting guarantee；
* EXIF orientation、透明度、压缩质量、字体、DPI、缩放和截图伪影可能影响识别；
* region 是 OCR engine observation，不是取证级 pixel annotation。

因此：

* `completed + 0 text` 不证明图片中没有可读或有意义的文字；
* candidate 0 hit 不证明原图没有 IOC；
* candidate hit 需要回看原图并由后续 Evidence / Claim workflow验证；
* OCR 文字不能替代原始截图的 hash、bytes 和 Evidence ID；
* 当前主机结果不能证明其他 language pack / OCR engine 会得到相同输出。

## 9. Replay / side effects

该 Tool 无 domain mutation：

* completed replay返回 exact original ToolOutcome，不重新 OCR；
* blocked / failed / cancel / timeout 不返回 partial text、line、word 或 IOC；
* process 启动后 backend crash 继续使用 existing Runtime recovery语义；
* 新 ToolCall 可重新观察当前 host OCR capability，但不得改写旧 ToolOutcome；
* parser / decoder失败不能伪装成 0-text completed；
* 不创建 Evidence、Artifact、Graph、Task、Claim、Command 或额外 Audit。

## 10. UI

AI Investigation Console 提供 `zh-CN` / `en-US` 专用 result card：

1. engine、recognizer language、image format / dimensions 和 observation time；
2. recognized text，可复制但明确标记 `OCR-derived / advisory`；
3. line / word counts、truncation 和 region坐标；
4. IOC candidates显示 kind / value / line / region，并提示需要回看原图；
5. 0-text、blocked、failed 与 truncated使用不同、非“安全绿色”的视觉语义；
6. 长文本、URL、hash 和坐标在 `1280×720` / `1440×900` 不产生水平溢出；
7. Import 页面提供 `image_file` 入口与“PNG/JPEG、无上传、无事实升级”双语说明。

Console v1 不把 raw image 传给 MiniMax，也不在结果卡中重新读取或渲染原图；原始
Evidence继续由既有 Evidence inspector / Handoff保全和查看。

## 11. RED → GREEN / release Gate

### 11.1 Backend

1. `image_file` binary-safe import、Paste Text拒绝和无 import-time IOC scan；
2. strict input 与 exact 第40个 Registry；
3. fixed PowerShell 5.1 / WinRT API、script digest、argv与minimal environment；
4. PNG / JPEG header、byte / dimension / pixel bounds；
5. strict duplicate / unknown / missing / type / timestamp / language parser；
6. line / word / region / count / text / output truncation consistency；
7. deterministic OCR-derived IOC candidate + line region anchor；
8. current-Case / source type / path / hash / reparse / pre-post tamper Gate；
9. host / language / decode / resource / cancel / timeout / nonzero / oversized /
   invalid UTF-8 failure mapping；
10. no raw / path / secret / no-fact和 completed replay。

### 11.2 Native / package

1. Windows 11 source path使用动态生成的中英文 PNG / JPEG synthetic fixture；
2. 至少验证中文、英文、IPv4 / domain candidate和 word rectangle；
3. clean embedded portable dedicated probe；
4. existing packaged Runtime regressions、Agent Runtime、portable full smoke、
   frontend build与strict manifest；
5. 最终portable不残留 fixture、OCR text、scratch、`.pyc`、Case 或secret。

Windows 10 Guest实际 OCR 作为独立 follow-up Gate；在真实输出出现前只声明
Windows 11 source / packaged和 Windows 10 / 11 API target，不得用PowerShell parser
test替代 Windows 10 Guest evidence。

## 12. 非目标

v1 不做：

* Tesseract / PaddleOCR、模型下载、自动语言安装或云端 OCR；
* BMP / GIF / TIFF / PDF / HEIC、视频帧、压缩包成员或磁盘镜像 OCR；
* handwriting guarantee、table / form / layout reconstruction、translation；
* image enhancement、deskew、denoise、crop、rotation或人工 region选择；
* raw image到 MiniMax multimodal直接上传；
* 自动创建 Graph / Claim / confirmed fact或自动 promotion；
* malware/reputation判定、主机感染或incident attribution；
* 真实客户截图、Windows 10 Guest、physical cross-host、legal admissibility、
  RBAC、code signing或public Windows binary完成声明。
