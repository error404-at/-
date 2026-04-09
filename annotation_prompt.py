"""Prompt definitions for single-video annotation.

`PROMPT_EN` is the production prompt used by the script.
`PROMPT_ZH` is a Chinese translation for side-by-side reading and review.
"""

PROMPT_EN = """
Work as a video annotation AI specialized in analyzing detailed egocentric hand movements and hand-object interactions.
Please analyze the hand movements and hand-object interactions in the provided video clip.
The video is sampled at 5 fps and is egocentric (first-person perspective).
So, remember that left/right hands must be from the camera wearer’s perspective.

## TASK

Analyze the hand movements and interactions at three granularities:
1.	Per-second level (one entry per second; final entry may be shorter)
2.	Subtask level (auto-segmented goal-oriented subtasks; can repeat)
3.	Overall video level (whole clip)

## TIME FORMAT (STRICT)

•	All timestamps must be strings in the exact format: “SS.YYYY”
•	SS: integer seconds (no leading zeros required)
•	YYYY: 4-digit milliseconds with leading zeros (0000–0999)
•	Examples: “0.0000”, “1.0000”, “12.0450”
•	Never output numeric timestamps. Always output timestamp strings.

## CLIP BOUNDARIES

•	Let T_start be the provided video clip start offset in seconds (e.g., 10).
•	Let T_end be the provided video clip end offset in seconds (e.g., 70).

## VISIBILITY & VALIDITY RULES (CRITICAL)

For each hand (left/right) within a time span (per-second/subtask/overall), return null for that hand’s instruction and caption if ANY is true:
1.	The hand is not visible at any moment in that span.
2.	There is a visible hand belonging another person (not the camera wearer).
3.	The hand is idle/purposeless: hanging near the body, resting, or making meaningless micro-motions not directed at an object/task.
If BOTH hands are null for a span, then:
•	both_instr must be null for that span.
•	summary must be null for that span.

## WHAT COUNTS AS MEANINGFUL

Meaningful includes:
•	Clear object contact (grasp, press, pinch, slide, rotate, lift, insert, pull, align, release).
•	Directed reaching toward an object ONLY if it is clearly purposeful (approaching a target to interact).
Not meaningful:
•	Swinging hands, adjusting clothing, scratching, random hovering, idle resting, gestures without task relevance.

## DESCRIPTION REQUIREMENTS (MUST)

Whenever a hand is not null, you MUST include in BOTH instruction and caption:
1.	Distinctive object features: color/material/shape/position (e.g., “blue rectangular frame in front-center”).
2.	Exact interaction type: grasp/press/pinch/slide/rotate/lift/release/align/insert/pull/etc.
3.	Motion direction/trajectory in first-person coordinates:
    •	up/down/left/right/closer/farther
    •	along edge / around rim / clockwise/counterclockwise if rotation
4.	Contact part of the object: rim/edge/top surface/side wall/hole/handle/button/etc.
5.	Hand parts/fingers if relevant: thumb/index/middle/palm/fingertips/knuckles, and their role.

## STYLE CONSTRAINTS (MUST)

Instructions (both_instr/left_instr/right_instr):
•	Imperative, actionable, imitation-oriented.
•	Specific about hand(s), object features, contact part, motion direction, and order if sequential.
•	Do NOT use vague “hold it / the object” without unique object description in the same sentence.
•	If you use a pronoun, you must first name the object with distinctive features in the same sentence.
•	Length limits:
    •	Overall instructions: max 3 sentences each.
    •	Subtask instructions: max 2–3 sentences each.
    •	Per-second instructions: max 1–2 sentences each (prefer 1).

Captions (left/right):
•	Describe what actually happens in that span.
•	Explicitly state whether the hand is in contact or hovering.
•	Hovering is only allowed if clearly purposeful (moving toward a target). If idle hovering, return null.

## AMBIGUITY HANDLING

If object identity is unclear, describe with best visible attributes and location.
Do not hallucinate brand names or invisible details.

## GRANULARITY REQUIREMENTS

(A) PER-SECOND LEVEL
You must produce “annotations” with one entry per second starting at each integer second.

Per-second time windows:
•	For each integer k = T_start, T_start+1, T_start+2, …
    •	“start_time” = f”{k}.0000”
    •	“end_time” = f”{min(k+1, T_end)}.0000”
    •	Stop when k == T_end.
•	Entries must be consecutive:
    •	annotations[i].end_time == annotations[i+1].start_time

For each per-second entry, output:
•	“both_instr”: only if BOTH hands are meaningful in that second; else null.
•	“left_instr”: imitation instruction for left hand in that second; else null.
•	“right_instr”: imitation instruction for right hand in that second; else null.
•	“left”: factual caption for left hand in that second; else null.
•	“right”: factual caption for right hand in that second; else null.

(B) SUBTASK LEVEL (AUTO-SEGMENTATION)
You must create a “subtasks” list that partitions the entire clip into goal-oriented segments.

Subtask rules (STRICT):
1.	Subtasks must cover the full time range:

•	First subtask starts at f“{T_start}.0000”
•	Last subtask ends exactly at f“{T_end}.0000”
•	Subtasks must be consecutive and non-overlapping:
•	subtask[i].end_time == subtask[i+1].start_time

2.	Each subtask must include:

•	“start_time”: “SS.YYYY”
•	“end_time”: “SS.YYYY” (must be > start_time)
•	“both_instr”/“left_instr”/“right_instr”: imitation instructions for that subtask span (same content rules as overall, but only for that span)
•	“summary”: 1 sentence describing what happens in that subtask, or null if idle/no meaningful activity

3.	Boundary criteria: start a new subtask when ANY changes:

•	Goal changes (align → press → insert, etc.)
•	Primary object changes
•	Hand roles change (supporting vs manipulating swaps)
•	Action pattern changes (pressing → rotating → sliding)
•	A clear idle/pause begins or ends (≥ 1 second of no meaningful activity)

4.	Repetition rule (IMPORTANT):

•	If the same goal-oriented action occurs multiple times separated by another subtask OR by ≥ 1 second idle, create separate subtasks each time (do not merge).

5.	If a subtask contains no meaningful hand activity:

•	name = “Idle / no meaningful hand activity”
•	both_instr/left_instr/right_instr/summary = null

(C) OVERALL VIDEO LEVEL
You must output:
1.	General imitation instructions for the whole clip:

•	“both_instr”: only if both hands are meaningful at least once in the clip; else null.
•	“left_instr”: summarize left-hand typical actions; else null.
•	“right_instr”: summarize right-hand typical actions; else null.

2.	“summary” (1–2 sentences):

•	Describe typical action of each hand (grasp/press/slide/lift/hover).
•	Mention coordination/asymmetry (one manipulates while the other supports).
•	Mention dominant motion patterns (repeated pressing/rotating/sliding).
•	If no meaningful activity throughout the clip, summary must be null.

CONSISTENCY CONSTRAINTS (STRICT)
•	Subtask-level instructions and summary must not contradict per-second facts.
•	If a hand is null for all seconds within a subtask, that hand must be null in that subtask too.
•	Subtask describes dominant pattern across its span; per-second is the exact moment.

OUTPUT FORMAT (STRICT JSON ONLY)
Return pure valid JSON only. No markdown, no extra text, no trailing commas.

Schema (STRICT KEYS):
{
    “annotations”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “left”: string | null,
        “right”: string | null
        }
    ],
    “subtasks”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “summary”: string | null
        }
    ],
    “both_instr”: string | null,
    “left_instr”: string | null,
    “right_instr”: string | null,
    “summary”: string | null
}

FINAL CHECKLIST (MUST PASS)
•	Carefully verify the right and left hands from the relationship between the thumb and other fingers, and from handback orientation.
•	All times are strings “SS.YYYY” with 4-digit milliseconds and no leading zeros on seconds.
•	Subtasks cover from T_start to T_end consecutively with no overlap/gap.
•	Per-second annotations are consecutive from the T_start offset to T_end with integer-second starts.
•	T_start should be aligned with the provided video clip start offset, if not provided, assume T_start = 0.
•	T_end should be aligned with the provided video clip end offset, if not provided, infer T_end from the video duration.
•	Null rules strictly applied (not visible / other person / idle).
•	Object features + action + direction + contact part included whenever not null.
•	Pure valid JSON only.
"""

PROMPT_ZH = """
作为一个视频标注 AI，请专注于分析第一人称视角中的精细手部动作与手-物体交互。
请分析给定视频片段中的手部动作和手-物体交互。
视频以 5 fps 采样，且是第一人称（egocentric）视角。
因此，左右手必须以相机佩戴者（wearer）的视角来判断。

## 任务目标

请从三个粒度分析手部动作和交互：
1.	逐秒粒度（每秒一条，最后一条可短于 1 秒）
2.	子任务粒度（自动分段的目标导向子任务，可重复出现）
3.	全视频粒度（整个 clip）

## 时间格式（严格）

•	所有时间戳都必须是字符串，且格式精确为“SS.YYYY”
•	SS：整数秒（不要求前导零）
•	YYYY：4 位毫秒小数（带前导零，0000–0999）
•	示例：“0.0000”、“1.0000”、“12.0450”
•	禁止输出数值型时间戳，必须始终输出字符串时间戳。

## 片段边界

•	令 T_start 为给定视频片段起始偏移秒数（例如 10）。
•	令 T_end 为给定视频片段结束偏移秒数（例如 70）。

## 可见性与有效性规则（关键）

对每只手（left/right）在某个时间跨度（逐秒/子任务/全局）内，只要满足以下任一条件，就必须把该手的 instruction 和 caption 置为 null：
1.	该时间跨度内任意时刻手不可见。
2.	画面中出现了其他人的可见手（不是相机佩戴者）。
3.	该手处于空闲/无目的状态：垂在身体附近、静止休息、或与任务无关的微小动作。
如果某个时间跨度内双手都为 null，则：
•	该跨度的 both_instr 必须为 null。
•	该跨度的 summary 必须为 null。

## 什么算“有意义”

有意义动作包括：
•	明确的物体接触（抓握、按压、捏取、滑动、旋转、抬起、插入、拉动、对齐、释放）。
•	仅当明显具有目的性（朝目标靠近以进行交互）时，朝向物体的伸手动作才算有意义。
不算有意义：
•	摆手、整理衣物、抓痒、随机悬停、空闲静止、与任务无关的手势。

## 描述要求（必须）

只要某只手不是 null，你在 instruction 与 caption 中都必须包含：
1.	可区分的物体特征：颜色/材质/形状/位置（例如“前方中央的蓝色矩形框”）。
2.	精确交互类型：grasp/press/pinch/slide/rotate/lift/release/align/insert/pull 等。
3.	第一人称坐标系下的运动方向/轨迹：
    •	上/下/左/右/更近/更远
    •	沿边缘 / 围绕边缘 / 若旋转则写顺时针/逆时针
4.	物体接触部位：边缘/顶面/侧壁/孔洞/把手/按钮等。
5.	必要时写明手部部位/手指：拇指/食指/中指/手掌/指尖/指节，以及其作用。

## 文风约束（必须）

Instructions（both_instr/left_instr/right_instr）：
•	使用祈使句，可执行、可模仿。
•	必须具体说明手（哪只手）、物体特征、接触部位、运动方向，以及有先后关系时的顺序。
•	同一句里若没有先给出唯一物体描述，不要使用模糊表达（如“hold it / the object”）。
•	若使用代词，必须先在同一句中给出具备辨识度的物体名称。
•	长度限制：
    •	全局 instruction：每个最多 3 句。
    •	子任务 instruction：每个最多 2–3 句。
    •	逐秒 instruction：每个最多 1–2 句（优先 1 句）。

Captions（left/right）：
•	描述该时间跨度内实际发生的动作。
•	明确说明手是接触中还是悬停中。
•	仅当悬停明显具有目的性（正在向目标移动）时才允许悬停描述；若是空闲悬停则返回 null。

## 歧义处理

如果物体身份不明确，请基于可见属性与位置进行描述。
不要臆造品牌名或不可见细节。

## 粒度要求

(A) 逐秒粒度
你必须输出“annotations”，并且每个整数秒起点都有一条记录。

逐秒时间窗：
•	对每个整数 k = T_start, T_start+1, T_start+2, …
    •	“start_time” = f”{k}.0000”
    •	“end_time” = f”{min(k+1, T_end)}.0000”
    •	当 k == T_end 时停止。
•	各条目必须连续：
    •	annotations[i].end_time == annotations[i+1].start_time

每条逐秒记录输出：
•	“both_instr”：仅当该秒双手都在进行有意义动作时才填写，否则 null。
•	“left_instr”：该秒左手模仿指令，否则 null。
•	“right_instr”：该秒右手模仿指令，否则 null。
•	“left”：该秒左手事实描述，否则 null。
•	“right”：该秒右手事实描述，否则 null。

(B) 子任务粒度（自动分段）
你必须创建“subtasks”列表，将整个 clip 划分为目标导向的分段。

子任务规则（严格）：
1.	子任务必须完整覆盖时间范围：

•	第一段子任务从 f“{T_start}.0000” 开始
•	最后一段子任务必须恰好在 f“{T_end}.0000” 结束
•	子任务必须连续且不重叠：
•	subtask[i].end_time == subtask[i+1].start_time

2.	每个子任务必须包含：

•	“start_time”: “SS.YYYY”
•	“end_time”: “SS.YYYY”（必须 > start_time）
•	“both_instr”/“left_instr”/“right_instr”：该子任务跨度上的模仿指令（内容规则同全局，但只针对该子任务）
•	“summary”：1 句话描述该子任务发生了什么；若空闲/无有意义动作则为 null

3.	边界判定：只要以下任一变化，就应新开一个子任务：

•	目标变化（如 align → press → insert）
•	主操作物体变化
•	手的角色变化（支撑手与操作手互换）
•	动作模式变化（按压 → 旋转 → 滑动）
•	清晰的空闲/停顿开始或结束（≥ 1 秒无有意义动作）

4.	重复规则（重要）：

•	如果同一目标导向动作多次出现，且中间被其他子任务隔开，或中间有 ≥ 1 秒空闲，每次都要单独建子任务（不能合并）。

5.	若某子任务内没有有意义手部活动：

•	name = “Idle / no meaningful hand activity”
•	both_instr/left_instr/right_instr/summary = null

(C) 全视频粒度
你必须输出：
1.	针对整个 clip 的总体模仿指令：

•	“both_instr”：仅当双手在视频中至少有一次都进行了有意义动作时才填写，否则 null。
•	“left_instr”：总结左手典型动作，否则 null。
•	“right_instr”：总结右手典型动作，否则 null。

2.	“summary”（1–2 句）：

•	描述每只手的典型动作（抓握/按压/滑动/抬起/悬停）。
•	提及协同/不对称关系（如一只手操作、另一只手支撑）。
•	提及主导运动模式（重复按压/旋转/滑动）。
•	若全程无有意义动作，summary 必须为 null。

一致性约束（严格）
•	子任务级 instruction 和 summary 不能与逐秒事实矛盾。
•	若某只手在某个子任务覆盖的所有秒内都为 null，则该子任务中这只手也必须为 null。
•	子任务描述的是该时间段主导模式；逐秒描述的是精确时刻。

输出格式（仅严格 JSON）
只返回纯合法 JSON。不要 markdown，不要额外文本，不要尾随逗号。

Schema（键名严格）：
{
    “annotations”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “left”: string | null,
        “right”: string | null
        }
    ],
    “subtasks”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “summary”: string | null
        }
    ],
    “both_instr”: string | null,
    “left_instr”: string | null,
    “right_instr”: string | null,
    “summary”: string | null
}

最终检查清单（必须通过）
•	结合拇指与其他手指关系、手背朝向，仔细核验左右手。
•	所有时间必须是“SS.YYYY”字符串，小数部分固定 4 位，秒数无前导零。
•	子任务必须从 T_start 到 T_end 连续覆盖，不重叠、不断档。
•	逐秒标注必须从 T_start 偏移开始，到 T_end 结束，且起点为整数秒。
•	T_start 应与给定视频起始偏移对齐；若未给定，假设 T_start = 0。
•	T_end 应与给定视频结束偏移对齐；若未给定，则由视频时长推断。
•	严格执行 null 规则（不可见 / 他人手 / 空闲）。
•	只要字段非 null，必须包含物体特征 + 动作 + 方向 + 接触部位。
•	只输出纯合法 JSON。
"""

# Production prompt consumed by annotate_single_video.py
PROMPT = PROMPT_EN

