# Keil 工程交接体检 · 0.2.0

[English](README.md)

交作业、固件交接或换电脑前先查一遍。工具支持 51 单片机 C51 的
`.uvproj` 和 STM32 等 Arm MDK 的 `.uvprojx`，不需要 Keil、联网、
编译或开发板，不修改工程内容。

## 安装与试用

Python 3.10+。将本仓库下载并解压，在项目根目录的虚拟环境中执行：

```sh
python -m pip install .
uvhandoff --version
uvhandoff uv-handoff-check/examples/c51 --fail-on warning
uvhandoff uv-handoff-check/examples/good --fail-on warning
uvhandoff uv-handoff-check/examples/bad --json
```

依次是 51 示例、MDK 正常示例和旧的故障示例。前两个退出 0；
故障示例有 9 条发现，退出 1。工具安装后也可叫 `keil-handoff`。
如果有发布的离线 wheel，下载后可执行
`python -m pip install --no-deps <wheel路径>`。运行时零第三方依赖。
不需要安装也能直接用原脚本：

```sh
python uv-handoff-check/uvhandoff.py "D:/我的解压工程"
python uv-handoff-check/uvhandoff.py "D:/工程/MDK-ARM/Demo.uvprojx" --root "D:/工程"
python uv-handoff-check/uvhandoff.py "D:/工程" --json
```

需要把整个工程目录都传给工具，因为 `../Drivers/` 等依赖可以位于
项目文件的上一级。不要直接传 ZIP；先自己解压。选择
`--fail-on warning` 可让 CI 连警告都卡住，默认只对错误失败。
退出码：0=未达到失败阈值，1=达到阈值，2=输入有误、报告不完整。

## 报告和处理顺序

| 发现 | 处理 |
|---|---|
| missing-file / missing-directory / wrong-kind / missing-path-field | 先按工程引用补齐实际源文件、头文件目录、链接脚本；不要盲目找同名文件代替。 |
| empty-linker-input | 已开启自定义链接输入，但未配置具体文件。 |
| case-mismatch / ambiguous-case | 将引用与实际文件名大小写统一；同目录仅大小写不同的文件也可能冲突。 |
| machine-path / outside-root / dynamic-path / link-skipped | 本机盘符、UNC、越界、变量、Pack 路径或链接依赖需要人工处理。不会读取或回显外部绝对路径。 |
| conflicting-toolset / toolset-mismatch | 检查 C51/Arm 目标配置是否混用。 |
| shared-output-dir / output-name-overlap | 将 Debug、Release 等目标分别设置输出目录/文件名。 |
| object-stem | 不同路径有同名源码，可能影响外部脚本或 map 读取；不代表编译一定失败。 |

报告列出每个目标声明的工具链、器件、Pack ID 和已有的 Arm 编译器
标志（not-6 仅表示未选择 AC6）。它不判断本机真的安装了哪一个编译器，或芯片包是否可用。

本版增加：C51 的 C/汇编 include 路径、显式命令文件；MDK 的显式
ScatterFile、LinkerInputFile 和库目录；部分显式分组/单文件 include。
自动生成/明确禁用的链接脚本设置不会误报为缺失。支持 BOM UTF‑16
和声明了 GBK 系列编码的旧工程 XML。

**先体检，再用真实 Keil Rebuild 验证。** 不分析 C 源码、宏、
RTE/Pack 依赖、自动生成文件流程、原始编译参数、脚本内容、具体内存分配，
也不模拟复杂选项继承、烧录或硬件。尚未生成的输出对象可能被标成缺失，
需自己确认生产顺序。只检查包内 XML 和路径/目录属性，不自动执行、
上传或改写。使用稳定可信的完整解压目录，不是对抗并发修改的安全沙箱。
详细 XML/字段边界看[英文说明](README.md)。

## 真实样例怎么复验

[官方示例扫描记录](../docs/keil-acceptance.md)包含实际 C51 和 MDK
开源工程的固定提交、运行命令和发现分类。它是实测工具效果，
**不是第三方用户数、真实板级测试或用户反馈**。随库示例全部是
合成的路径结构，不包含可烧录工程或第三方源码。

[提交真实使用问题](../CONTRIBUTING.md) · [安全问题](../SECURITY.md) · [更新日志](../CHANGELOG.md) · [MIT](../LICENSE)
