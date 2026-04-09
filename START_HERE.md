# 数据标注实验上手指南

这份指南面向当前仓库的单视频标注实验流程，目标是让你快速跑通、稳步做 prompt 优化、并系统记录 corner case。

## 1. 先理解当前项目边界

当前仓库核心入口只有一个：

- `annotate_single_video.py`：单视频标注脚本（实验主入口）

配套说明：

- `ANNOTATE_SINGLE_VIDEO.md`：脚本参数和运行方式
- `ANNOTATION_EXPERIMENT_TASK_REQUIREMENTS.md`：实验目标、重点错误 case、评估关注点
- `video_samples/sample_manifest.json`：抽样来源和视频清单

## 2. 哪里可以改，哪里先别改

优先可改（建议你主要在这里工作）：

- `annotate_single_video.py` 中的 `PROMPT`
- 运行参数：`--model`、`--thinking-budget`、`--max-retries`
- 评估脚本（你后续可新增），用于统计错误类型与占比

先不要改（除非你明确知道影响范围）：

- `normalize_result(...)`：输出结构整理与时间连续性校验
- `parse_time_string(...)` 与时间格式校验相关逻辑
- `build_video_part(...)` 的视频输入结构（`Part/file_data/video_metadata`）
- 输出字段命名（`summary/instructions/subtasks/per-second`）

原因：你这次任务重点是 prompt 和配置实验，不是重写 pipeline 协议。

## 3. 一次最小可跑通流程

1. 安装依赖

```powershell
python -m pip install google-genai
```

2. 配置 API key（用户环境变量）

```powershell
setx GEMINI_API_KEY "your_api_key"
```

3. 跑一个最小样例（建议先用命令行直接传 `--api-key`，避免环境变量刷新问题）

```powershell
python annotate_single_video.py "https://your/video.mp4" --api-key "your_api_key"
```

4. 固定输出到文件，便于后续对比

```powershell
python annotate_single_video.py "https://your/video.mp4" --output .\runs\baseline.json
```

## 4. 推荐实验节奏（每轮只改一个变量）

1. 固定一批验证视频（统一回归集，不要每轮换数据）
2. 只改一个变量：
   - 仅改 prompt，参数不变；或
   - 仅改 `thinking_budget`，prompt 不变
3. 每轮输出保存到独立目录（例如 `runs/exp_001_*`）
4. 对比以下关键指标：
   - 多人场景 null 规则是否遵守
   - 时间戳是否连续且覆盖完整 clip
   - JSON 合法率
   - 过度脑补比例

## 5. Corner Case 记录模板（建议你每轮都记）

建议维护一个 `error_log.csv`（可新建），每行一条错误：

- `video_id`
- `exp_id`
- `error_type`（例如 `multi_person_not_null` / `timestamp_gap` / `json_invalid`）
- `severity`（`high/medium/low`）
- `raw_snippet`
- `expected_behavior`
- `fix_hint`（下一轮 prompt 怎么改）

这样你很快就能把“感觉不对”变成“可统计、可回归”的问题列表。

## 6. 你可以马上做的第一轮

1. 跑 baseline（不改 prompt，`thinking_budget=1024`）
2. 挑 20 个多人场景 + 20 个时间戳高风险场景做小回归集
3. 记录错误类型分布
4. 仅对一个错误类型改 prompt，再跑第二轮

这个节奏会比“直接大改 prompt”稳定很多。
