# 听题：中文数学配音听审队列 · 0.1.0

给录制网课、题解的人：拿已有的 WAV、字幕和逐段转写，优先跳到容易改变题意的句子。不是朗读工具，也不做自动发音评分。无需装 ASR 模型、调用服务或上传音频。本工具独立于 ttsproof；当前没有上游 PR。

## 先试一下

Python 3.10+，标准库；Windows 的 python 可以替换成 py。由 fixture.py 本地生成的样例 WAV 是**纯静音计时夹具**，参考文字和模拟转写都是人为编写，不能用来证明语音识别能力。

    python fixture.py demo-input
    python review.py demo-input/fixture.srt demo-input/fixture.wav demo-out --side demo-input/side.json
    python -m unittest -v test_review.py

打开 demo-out/review.html；上传处选择刚生成的 fixture.wav。实际使用换成同一录音的 PCM WAV、自带时间轴的同轨 SRT 和可选的逐句 side.json。文件选择是浏览器本地读取，并不上传。选错音频会因 SHA-256 不同被拒绝。界面可以筛选、跳转到整句、标记「需重录/听不准」，导出 JSON；没有假装已经替你听过。请关页前导出，记录默认不会留存在浏览器。

    python review.py captions.srt recording.wav output --side aligned.json

aligned.json 是一个数组，每项示例：`{"id":"1","spoken":"这里是负八。","asr":"这里是富八。" }`。ID 必须是 SRT 里原有的段号；未知 ID 或重复 ID 会直接报错。允许某段没有转写。「配音稿」指真正送给朗读器的文本；「画面字幕」可用符号、省略或改述，不应该直接拿整句字幕算错字率。

也可给 `--side` 传入上游 ttsproof 的 report.json（`samples[].id/original_text/asr_text`），前提是**逐句生成且 ID 对齐**。不支持将整章识别结果按序硬塞到每句。忽略上游的 pass 字段，不重复生成语音，不修改上游文件。

## 局限

不是 ASR、发音评分器或公式解析器。只标记部分数字、符号和数学术语；转写与参考相同不代表发音、节奏正确。标记也不等于读错，必须回到该段音频人工判断。报告包含字幕和转写，用完请单独保管。上游 JSON 接口与许可见 [归属说明](../THIRD_PARTY.md)。

## English quick start

Given **single-track SRT captions and a matching PCM WAV**, prepare an offline, sentence-level listening queue for Mandarin mathematics. Optionally supply a sidecar containing the actual spoken script and an aligned transcript. Numbers, negation or confusable terms may affect the meaning; flags are prompts to listen, **not pronunciation scores or proof of mistakes**.

From this directory (Python 3.10+, standard library):

```sh
python fixture.py demo-input
python review.py demo-input/fixture.srt demo-input/fixture.wav demo-output --side demo-input/side.json
python -m unittest test_review.py
```

Open `demo-output/review.html` and use the file chooser to select the same WAV; its SHA-256 is checked locally. Filter the queue, click a sentence to seek, select a verdict, then export your decisions before closing the page. The bundled recipe generates silence and invented text; it demonstrates alignment and interaction, not recognition quality. Replace the synthetic inputs with your own authorized materials to review real recordings.

A sidecar is an array such as `[{"id":"1","spoken":"这里是负八。","asr":"这里是富八。"}]`; IDs must match SRT cue IDs, and duplicate or unknown IDs are rejected. A per-cue ttsproof report is also accepted (see [attribution](../THIRD_PARTY.md)); an unsegmented full-lecture transcript is not. No TTS/ASR model, cloud account or upstream installation is required. HTML, JSON and exported decisions may reveal caption text; do not publish them unintentionally.
