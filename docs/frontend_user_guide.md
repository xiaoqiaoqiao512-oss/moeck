# CheckView 前端使用说明（从零搭建到日常使用）

## 1. 文档目的与适用范围

本说明面向以下场景：

1. 第一次接触本项目，需要从环境准备开始完整跑通。
2. 需要通过图形界面串联 `make_train.py`、`visualize.py`、`check.py` 三个脚本。
3. 需要给团队成员提供可复现、可排错、可维护的标准操作文档。

本文档重点是“操作细节 + 参数语义 + 输出解释 + 故障排查”，不是代码教学。

---

## 2. 工具链概览

前端 `simple_frontend.py` 是一个任务编排器，本身不做算法处理，职责是把参数收集后调用脚本。

标准流程：

1. Make：人工框选标注，生成 JSONL。
2. Visualize：读取 JSONL 和图像，绘制可视化结果。
3. Check：对比 GT 与 PRED 的布局关系，输出评估分数。

注意事项：

1. 前端一次只允许一个任务运行。
2. 所有子进程输出都汇总到同一个日志面板。
3. 日志末尾 `"[done] 退出码：X"` 是执行结果判断的第一依据。

---

## 3. 项目目录与文件角色

关键文件：

- `simple_frontend.py`：GUI 入口，负责组装命令并启动子进程。
- `make_train.py`：人工标注与可选拆分脚本。
- `visualize.py`：single / compare 可视化脚本。
- `check.py`：布局关系评估脚本。

默认数据路径（可在界面修改）：

- 输入图像目录：`data/train`
- 标注输出：`data/train.jsonl`
- 可视化输出：`data/vis_out` 或 `data/visualize`

---

## 4. 环境准备（从零开始）

### 4.1 推荐环境

- 操作系统：Windows 10/11
- Python：3.10 及以上（推荐 3.12）
- 图形能力：可使用 tkinter 与 OpenCV 窗口

### 4.2 创建与激活 Conda 环境

在项目根目录执行：

~~~powershell
conda create -n moeck python=3.12 -y
conda activate moeck
~~~

首次在 PowerShell 使用 conda 时，如果提示无法激活，可先执行：

~~~powershell
conda init powershell
~~~

然后重开终端，再执行 `conda activate moeck`。

### 4.3 安装依赖

~~~powershell
python -m pip install --upgrade pip
python -m pip install opencv-python numpy beautifulsoup4 scipy tqdm
~~~

### 4.4 依赖自检

~~~powershell
python -c "import cv2,numpy,bs4,scipy,tqdm,tkinter; print('ok')"
~~~

输出 `ok` 即表示关键依赖可导入。

---

## 5. 启动前检查

执行前建议逐项确认：

1. 当前工作目录是项目根目录（例如 `E:\moeck`）。
2. Conda 环境已激活（例如 `moeck`）。
3. `simple_frontend.py`、`make_train.py`、`visualize.py`、`check.py` 文件存在。
4. 输入图像目录存在，且包含 `.jpg` / `.jpeg` / `.png`。
5. 输出目录所在磁盘有可用写入权限。

---

## 6. 前端启动与运行机制

### 6.1 启动命令

先激活 Conda 环境（示例名 `moeck`），再执行：

~~~powershell
python .\simple_frontend.py
~~~

未激活时也可直接执行：

~~~powershell
conda run -n moeck python .\simple_frontend.py
~~~

### 6.2 界面结构

1. 顶部区域：显示脚本目录、清空日志、打开脚本目录。
2. 中部页签：`Make`、`Visualize`、`Check`。
3. 底部日志面板：显示命令、标准输出、退出码。

### 6.3 日志判读规则

- `>>> ...`：实际执行的完整命令。
- 运行中输出：脚本实时日志。
- `[done] 退出码：0`：执行成功。
- `[done] 退出码：非0`：执行失败，需根据前文报错定位。

---

## 7. 数据格式约定（重点）

### 7.1 Make 输出 JSONL 行结构

每行是一个 JSON 对象，核心字段如下：

~~~json
{"image":"example.jpg","prefix":"QwenVL HTML","suffix":"<body><div class=\"table\" data-bbox= \"10,20,110,80\"></div></body>"}
~~~

字段说明：

- `image`：图像文件名（相对于图像目录）。
- `prefix`：固定前缀文本，来源于界面 `前缀（prefix）`。
- `suffix`：标注得到的 HTML 字符串。

### 7.2 HTML 与 bbox 约定

1. 前端标注生成 `data-bbox="x1,y1,x2,y2"` 形式坐标。
2. `visualize.py` 和 `check.py` 都依赖 bbox 信息进行绘制或评估。
3. 若某行缺失可解析的 bbox，可能导致“有样本但无绘制/无评估”。

---

## 8. Make 页签详解

`Make` 对应脚本 `make_train.py`。

### 8.1 参数映射

| 界面字段 | 命令参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|---|
| 输入图像目录 | `--input` | 路径 | `data/train` | 标注输入目录 |
| 输出 JSONL 文件 | `--output` | 路径 | `data/train.jsonl` | 标注结果输出 |
| 前缀（prefix） | `--prefix` | 字符串 | `QwenVL HTML` | 写入每行 `prefix` |
| 可视化输出目录 | `--visualize_path` | 路径 | `data/visualize` | 仅在保存可视化时生效 |
| 保存可视化图像 | `--save_visualize` | 开关 | 关 | 保存每张图的框选预览 |
| 调试模式 | `--debug` | 开关 | 关 | 输出更多调试日志 |

### 8.2 两个“反向开关”说明

界面里这两个选项默认勾选，但脚本参数是 `store_false` 语义：

1. `追加写入（默认启用）`
- 勾选时：不传 `--append`，实际行为是追加写入（`a`）。
- 取消勾选时：传 `--append`，实际行为变为覆盖写入（`w`）。

2. `跳过已标注（默认启用）`
- 勾选时：不传 `--skip`，会加载已有 JSONL 的 `image` 集合并跳过已处理图。
- 取消勾选时：传 `--skip`，不再跳过，全部按当前目录重跑。

### 8.3 标注交互行为

单图标注流程：

1. 使用鼠标拖拽框选 ROI。
2. 每个框会依次弹窗输入：标签、class（仅 `div`）、文本。
3. 可用标签严格限制为：`div`、`h2`、`p`。
4. 当 `class=image` 且标签是 `div` 时，文本会被置空。
5. 结束当前图像时，按 `Esc` 或产生无效框。

保存逻辑：

1. 当前图没有任何框选时，该图会被记为跳过，不写 JSONL。
2. 每写完一行会立即 `flush`，降低中断导致的数据丢失风险。

### 8.4 拆分参数

启用 `启用数据拆分` 后，映射如下：

| 界面字段 | 命令参数 | 默认值 | 说明 |
|---|---|---|---|
| 拆分随机种子 | `--split_seed` | `-1` | `<0` 时自动生成随机种子 |
| 拆分比例 | `--split_ratio` | `0.8` | 仅接受 `(0,1)` 区间 |
| 第一部分名称 | `--split_part1_name` | `train` | 影响输出文件名 |
| 第二部分名称 | `--split_part2_name` | `eval` | 影响输出文件名 |
| 拆分输出目录 | `--split_output_dir` | 空 | 空时使用 `output` 同级 `splits` |

输出文件命名：

1. `{stem}_{part1_name}_seed{seed}.jsonl`
2. `{stem}_{part2_name}_seed{seed}.jsonl`
3. `{stem}_split_seed{seed}.json`（元信息）

### 8.5 拆分时复制图像

开启 `拆分时复制图像` 会追加 `--split_copy_images`。

关键条件：

1. 必须提供有效 `split_image_dir`，否则会打印提示并跳过复制。
2. 目标目录可自定义，不填则使用自动命名目录。
3. 元信息 JSON 会写入复制统计（成功、缺失、失败、坏行数）。

---

## 9. Visualize 页签详解

`Visualize` 对应脚本 `visualize.py`，支持 `single` 与 `compare`。

### 9.1 通用参数

| 界面字段 | 命令参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|---|
| 图像目录 | `--image-dir` | 路径 | `data/train` | 原图读取目录 |
| 输出目录 | `--output-dir` | 路径 | `data/vis_out` | 渲染图输出目录 |
| limit | `--limit` | 整数 | `0` | `0` 表示不过滤，处理全部 |
| line | `--line` | 整数 | `2` | 框线宽 |
| size | `--size` | 浮点 | `0.5` | 标签文字大小 |
| debug | `--debug` | 开关 | 关 | 每 100 张打印一次进度 |

### 9.2 single 模式

额外参数：

| 界面字段 | 命令参数 | 默认值 | 说明 |
|---|---|---|---|
| single JSONL | `--jsonl` | `data/train.jsonl` | 输入 JSONL |
| single html_field | `--html-field` | `auto` | `auto` 优先 `suffix`，回退 `answer` |
| single draw_mode | `--draw-mode` | `semantic` | `semantic` 显示语义，`id` 显示编号+语义 |

single 输出内容：

1. 每张图输出一张渲染结果图。
2. 输出目录包含 `index.json`，记录 `summary` 与每图统计。

### 9.3 compare 模式

额外参数：

| 界面字段 | 命令参数 | 默认值 | 说明 |
|---|---|---|---|
| GT JSONL | `--gt-jsonl` | `data/train.jsonl` | GT 输入 |
| PRED JSONL | `--pred-jsonl` | `data/pred.jsonl` | 预测输入 |
| gt_field | `--gt-html-field` | `auto` | GT HTML 字段策略 |
| pred_field | `--pred-html-field` | `auto` | PRED HTML 字段策略 |
| compare show-id | `--show-id` | 开 | 为真时按 `id` 风格标注 |

compare 行为细节：

1. 仅处理 GT 与 PRED 都存在的 `image` 交集。
2. 左图渲染 GT，右图渲染 PRED，并在中间绘制分割线。
3. 输出同样会生成 `index.json`，包含 `gt_elements/pred_elements` 计数。

### 9.4 可视化失败的常见来源

1. 图片不存在：`missing_image` 增加。
2. HTML 为空或字段选错：`missing_html` 增加。
3. 输出写入失败：`failed_write` 增加。
4. JSON 解析失败：`invalid_json` 增加并打印行号。

---

## 10. Check 页签详解

`Check` 对应脚本 `check.py`，用于布局关系评估。

### 10.1 参数映射

| 界面字段 | 命令参数 | 类型 | 默认值 |
|---|---|---|---|
| GT JSONL | `--gt_path` | 路径 | `data/train.jsonl` |
| PRED JSONL | `--pred_path` | 路径 | `data/pred.jsonl` |
| gt_mode | `--gt_mode` | 枚举 | `auto` |
| pred_mode | `--pred_mode` | 枚举 | `auto` |
| min_score | `--min_score` | 浮点 | `0.2` |
| tag_penalty | `--tag_penalty` | 浮点 | `0.2` |
| contain_judge | `--contain_judge` | 整数 | `10` |
| row_judge | `--row_judge` | 浮点 | `0.6` |
| 保存结果 JSON | `--save_result` | 路径 | 空 |

`mode=auto` 行为：优先 `suffix`，为空时回退 `answer`。

### 10.2 评估逻辑摘要

1. 先在图像级做 GT/PRED 交集过滤。
2. 对每张图提取带 bbox 的元素。
3. 用匈牙利算法做元素匹配（文本相似度 + 标签惩罚）。
4. 统计四类关系准确率：`up_down`、`left_right`、`contain`、`row`。

最终总分定义为：

$$
SRC = \frac{Acc_{up\_down} + Acc_{left\_right} + Acc_{contain} + Acc_{row}}{4}
$$

### 10.3 参数调优方向

1. `min_score` 增大：匹配更严格，匹配对更少。
2. `tag_penalty` 增大：标签不一致影响更大。
3. `contain_judge` 增大：包含/同行判定对重叠像素要求更高。
4. `row_judge` 增大：同行判定更严格。

---

## 11. 从零跑通示例（建议先做一次）

### 11.1 启动前端

~~~powershell
python .\simple_frontend.py
~~~

### 11.2 运行 Make

建议最小起步配置：

1. 输入图像目录：`data/train`
2. 输出 JSONL：`data/train.jsonl`
3. 保持 `追加写入`、`跳过已标注` 勾选
4. 先标注 10 张图作为样本集

### 11.3 运行 Visualize(single)

建议配置：

1. 模式：`single`
2. JSONL：`data/train.jsonl`
3. 图像目录：`data/train`
4. 输出目录：`data/vis_out`
5. `limit=20`、`line=2`、`size=0.5`

### 11.4 运行 Check

建议配置：

1. GT：`data/train.jsonl`
2. PRED：你的预测文件（例如 `data/pred.jsonl`）
3. 先用默认阈值跑通
4. 记录 `SRC` 与四项子分，再做参数调优

---

## 12. 故障排查矩阵

### 12.1 点击运行后无明显输出

排查顺序：

1. 是否出现 `>>>` 命令行。
2. 是否弹出“已有任务正在运行”。
3. 脚本文件是否存在于脚本目录。
4. 退出码是否为 0。

### 12.2 提示文件不存在

常见原因：

1. 路径指向错误目录。
2. 文件名或扩展名错误。
3. 使用了相对路径但当前工作目录不正确。

处理建议：

1. 优先用“浏览”按钮选择路径。
2. 保持输入与输出路径在同一项目语境下。

### 12.3 Visualize 输出数量明显偏少

常见原因：

1. `limit` 设置过小。
2. HTML 字段模式选择错误，导致读取为空。
3. compare 模式下 GT/PRED 的 `image` 交集本身较少。

### 12.4 Check 得分异常低

优先检查：

1. GT 与 PRED 是否来自同一批图像。
2. HTML 中 bbox 是否可解析。
3. `gt_mode/pred_mode` 是否读取了正确字段。
4. 阈值参数是否过于严格。

### 12.5 Make 拆分未执行

可能原因：

1. 未勾选“启用数据拆分”。
2. `split_ratio` 不在 `(0,1)` 区间。
3. 标注输出为空，拆分函数直接返回。

---

## 13. 截图插入建议（用于交付版文档）

建议至少补齐以下截图：

1. 主界面全图。
2. Make 参数区与一次标注日志。
3. Visualize single 参数区与输出样例。
4. Visualize compare 输出样例（GT/PRED 并排）。
5. Check 参数区与结果日志。

截图建议统一记录：输入路径、参数值、输出目录，便于复现。

---

## 14. 维护与版本同步建议

当脚本参数、默认值或输出结构发生变化时，请同步更新以下章节：

1. 参数映射表。
2. 数据格式约定。
3. 故障排查矩阵。
4. 从零跑通示例。

这样可以保证文档长期保持“可直接执行”的状态。