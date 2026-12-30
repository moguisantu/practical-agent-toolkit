# 通知对照台 · 实验性原型 0.1

**要解决的问题**：旧消息说去图书馆，新消息只改了截止时间。怎么一眼看出究竟改了什么，不把另一班同名活动的提醒改掉？

**一分钟体验**：下载并用浏览器打开 `通知对照台.html` → 点「载入示例」→「核对变化」。先试「地点 + 截止一起改」，再试「同名班会」。不需要安装，不用登录，也不会访问日历。手机的文件/云盘预览若不运行脚本，请用支持本地 HTML 的浏览器打开或在电脑双击。

## 能用在哪，不能用在哪
适合两条较短、带清晰标签的中文通知。发送日期只在解析“明天、下周一”等相对日期时使用；严格按每条信息各自的发送日期。跨年不猜缺失年份；不解析单独“周五”、上午下午口语、无标点长段落、列表里的多场活动、图片/PDF、周期性提醒或时区切换。不接群聊、邮箱、真实日历或模型 API，不访问通讯录。

支持字段：活动时间、截止、地点、任务。时间和截止分开；新版没提到的字段绝不清空。相同单次编号才是程序匹配依据；相同标题不是证据。没有编号时可在读过原句后勾选「同一次」，但不能覆盖不同组别、不同标题或不同编号。重复使用的课程号、群号不可当作单次编号。如果来源编号本身误用，软件无法识别。操作只会改变当前页面的模拟预览，任何真实日历都不写。导出的 JSON 包含原句，按私密文件保管。刷新/清空后不保留输入，不做通知存档。

## 原句与引用
例：
- 原件：`编号：R-42；【读书会】时间：2026-12-30 19:00`
- 更新：`编号：R-42；【读书会】原定时间：2026-12-30 19:00；时间改为明天 19:00`（发送于 2026-12-30）。
- 结果：改期，2026-12-30 19:00 → 2026-12-31 19:00。新版的「原定时间」仅作核验，不是新的时间。如果它和原通知对不上，判待确认。高亮引用直接来自原文，偏移是 JavaScript UTF-16 下标。
- 普通口语“别按上回群里的，周五那场改老地方”会留待人工，不虚构日期、地址或所属活动。不要为了让工具出结论，花更长时间把口语改写成模板。

## 复验

运行 `node tests/run.js` 和 `node tests/challenge.js`。53 对通知及 204 项额外断言全部为合成用例，不是实际识别率。

## English quick start

Compare *two* short, labeled Chinese notices for the **same occurrence**. Open the offline `通知对照台.html` in a browser, load the reading-club sample and choose **核对变化** (compare). Or, from this directory:

```sh
node scripts/compare.js example.json
node tests/run.js
node tests/challenge.js
```

The sample moves the event from Dec 30 at 19:00 to Dec 31 at 19:00. Its JSON includes the original phrases, changed fields and `realWrites: 0`. Old/new notice dates resolve relative expressions separately. An identical title is not proof of identity: without an event-instance ID, review the evidence manually. Conflicting groups or IDs cannot be overridden. An ambiguous change is a request for review, not a guessed update. Photos, recurring events and multi-event text are out of scope.

The calendar preview is local and reversible; nothing is written to a calendar, inbox or server. Exported JSON may contain the full input notices; treat it as private. Fixtures and status counts are synthetic, not a measured accuracy rate on real messages.
