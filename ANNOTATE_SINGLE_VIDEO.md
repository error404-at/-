# 单视频标注脚本说明

## 文件

- 脚本: `annotate_single_video.py`
- Prompt 定义: `annotation_prompt.py`（包含 `PROMPT_EN` 英文原版与 `PROMPT_ZH` 中文对照）
- 作用: 输入一个视频链接，输出这个视频的一整条标注结果

这个脚本是从现有的 `annotate_all.py` 里抽出来的简化版本，保留了现有的 prompt 和单点输出格式，但去掉了这些能力：

- 多进程并发
- task log 读取
- 视频分段任务分发
- 缓存和已处理结果跳过
- 多段结果聚合
- 硬编码 API key

`base_url` 保持和现有脚本一致，默认还是：

```text
https://www.amutes.com/
```

## 输入输出

输入：

- 一个视频链接，例如 `https://xxx/path/video.mp4`

输出：

- 一份 JSON 标注结果
- 默认打印到标准输出
- 如果传 `--output`，则写到指定文件

输出格式保持当前单点格式：

```json
{
  "summary": "string | null",
  "instructions": {
    "both": "string | null",
    "left": "string | null",
    "right": "string | null"
  },
  "subtasks": [
    {
      "start_time": "SS.YYYY",
      "end_time": "SS.YYYY",
      "both_instr": "string | null",
      "left_instr": "string | null",
      "right_instr": "string | null",
      "summary": "string | null"
    }
  ],
  "per-second": [
    {
      "start_time": "SS.YYYY",
      "end_time": "SS.YYYY",
      "description": {
        "left": "string | null",
        "right": "string | null"
      },
      "instructions": {
        "both": "string | null",
        "left": "string | null",
        "right": "string | null"
      }
    }
  ]
}
```

## 依赖

至少需要：

- Python 3.10+
- `google-genai`

如果环境里还没装：

```bash
pip install google-genai
```

API key 不再硬编码，改成这两种方式之一：

1. 推荐：环境变量

```bash
export GEMINI_API_KEY="your_api_key"
```

Windows PowerShell 可用：

```powershell
setx GEMINI_API_KEY "your_api_key"
```

说明：脚本会优先读当前进程环境变量；在 Windows 下也会尝试读取用户环境变量（`setx` 写入的位置）。

2. 或者命令行传入

```bash
python annotate_single_video.py "https://xxx/video.mp4" --api-key "your_api_key"
```

## 最常用用法

直接打印 JSON：

```bash
python annotate_single_video.py "https://xxx/path/video.mp4"
```

写到文件：

```bash
python annotate_single_video.py \
  "https://xxx/path/video.mp4" \
  --output ./single_video_annotation.json
```

如果只想标某一段：

```bash
python annotate_single_video.py \
  "https://xxx/path/video.mp4" \
  --start-seconds 10 \
  --end-seconds 70 \
  --output ./clip_annotation.json
```

查看参数说明：

```bash
python annotate_single_video.py --help
```

## 参数说明

- `video_url`: 必填，视频链接
- `--output`: 可选，输出 JSON 文件路径
- `--api-key`: 可选，Gemini API key；不传则读取 `GEMINI_API_KEY`
- `--start-seconds`: 可选，起始秒数，默认 `0`
- `--end-seconds`: 可选，结束秒数；不传表示整段视频
- `--model`: 默认 `gemini-3-flash-preview`
- `--base-url`: 默认 `https://www.amutes.com/`
- `--api-version`: 默认 `v1beta`
- `--mime-type`: 默认 `video/mp4`
- `--fps`: 默认 `5`
- `--timeout-ms`: 默认 `90000`
- `--thinking-budget`: 默认 `1024`
- `--max-retries`: 默认 `3`

## 基本原理

脚本执行流程只有一条主线：

1. 读取命令行参数，拿到视频链接和 API key。
2. 构造一个 Gemini 请求，视频部分沿用现在脚本里的 `Part(file_data=..., video_metadata=...)` 方式。
3. 把现有 prompt 原样发给模型，不做 task 拆分，也不做多段调度。
4. 取回模型返回的 JSON。
5. 对返回结果做基础校验：
   - 顶层字段类型是否正确
   - `subtasks` 和 `annotations` 的时间格式是否符合 `SS.YYYY`
   - 每秒标注是否连续
   - 输出字段是否符合当前单点格式
6. 把模型原始格式整理成现在 pipeline 单点使用的格式：
   - 顶层 `instructions`
   - `subtasks`
   - `per-second`
7. 打印到 stdout 或写入指定文件。

## 和 `annotate_all.py` 的关系

这个脚本不是重写一套新逻辑，而是把 `annotate_all.py` 里最核心的“单次调用 Gemini 做单段标注”的部分单独拿出来，变成一个最小可直接调用的入口。

保留的东西：

- 现有 prompt
- 现有 base URL
- 现有模型默认值
- 现有单点输出结构
- 现有的基础响应校验思路

去掉的东西：

- 批处理任务编排
- worker 进程
- JSONL 分 worker 写盘
- 已处理分段跳过
- chunk 合并和汇总

## 失败时排查

如果模型返回的内容不是合法 JSON，或者时间格式不符合要求，脚本会把原始返回内容写到：

```text
./single_video_invalid_response.txt
```

方便你直接看原始响应哪里不对。
