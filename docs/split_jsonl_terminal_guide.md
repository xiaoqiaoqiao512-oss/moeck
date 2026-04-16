# split_jsonl 终端使用小文档

> 对应脚本：split_jsonl_by_seed.py

这是一份单独的终端使用说明，聚焦 JSONL 拆分和图片同步。

---

## 1. 这个脚本做什么

split_jsonl_by_seed.py 主要做三件事：

1. 读取输入 JSONL（自动忽略空行）。
2. 按 seed 打乱后，按比例拆成两份。
3. 可选同步图片（copy、move、hardlink）。

脚本会输出：

- part1 JSONL
- part2 JSONL
- 一份 meta JSON（记录 seed、数量、输出路径等）

---

## 2. 快速上手

### 2.1 最小可运行命令

~~~powershell
python .\split_jsonl_by_seed.py --input .\data\train.jsonl
~~~

说明：

- 未传 output_dir：默认输出到输入文件同目录。
- 未传 seed：默认 -1，会自动随机一个 seed。
- 默认比例 0.8（即 80%/20%）。

### 2.2 固定 seed 的可复现命令

~~~powershell
python .\split_jsonl_by_seed.py --input .\data\train.jsonl --seed 20260416 --train_ratio 0.8
~~~

这条命令适合团队协作，大家拿到同一 seed 可复现同样拆分结果。

---

## 3. 参数说明（详细）

### 3.1 必填参数

1. --input
- 含义：输入 JSONL 文件。
- 要求：路径必须存在。
- 示例：--input .\data\train.jsonl

### 3.2 常用可选参数

1. --output_dir
- 含义：拆分输出目录。
- 默认：空（输入文件同目录）。
- 示例：--output_dir .\data\splits

2. --seed
- 含义：随机种子。
- 默认：-1（自动随机）。
- 说明：传固定整数可复现。

3. --train_ratio
- 含义：第一部分占比。
- 默认：0.8。
- 约束：必须在 (0, 1) 区间。

4. --part1_name
- 含义：第一部分名称。
- 默认：train。

5. --part2_name
- 含义：第二部分名称。
- 默认：eval。

### 3.3 图片同步相关参数

1. --image_op
- 含义：图片处理方式。
- 可选：none、copy、move、hardlink。
- 默认：none。

2. --image_dir
- 含义：图片源目录。
- 注意：当 image_op 不是 none 时建议必须传。

3. --part1_img_dir
- 含义：第一部分图片输出目录。
- 默认：自动生成。

4. --part2_img_dir
- 含义：第二部分图片输出目录。
- 默认：自动生成。

---

## 4. 输出文件命名规则

假设输入是：

- input = data/train.jsonl
- seed = 20260416
- part1_name = train
- part2_name = eval

则常见输出为：

1. train_train_seed20260416.jsonl
2. train_eval_seed20260416.jsonl
3. train_split_seed20260416.json

其中第 3 个是 meta 文件，记录本次拆分信息。

---

## 5. 常见命令模板

### 5.1 只拆分 JSONL（不处理图片）

~~~powershell
python .\split_jsonl_by_seed.py \
  --input .\data\train.jsonl \
  --output_dir .\data\splits \
  --seed 12345 \
  --train_ratio 0.8 \
  --part1_name train \
  --part2_name eval \
  --image_op none
~~~

### 5.2 拆分并复制图片（推荐）

~~~powershell
python .\split_jsonl_by_seed.py \
  --input .\data\train.jsonl \
  --output_dir .\data\splits \
  --seed 12345 \
  --train_ratio 0.8 \
  --image_op copy \
  --image_dir .\data\train \
  --part1_img_dir .\data\splits\train_images \
  --part2_img_dir .\data\splits\eval_images
~~~

### 5.3 拆分并移动图片（谨慎）

~~~powershell
python .\split_jsonl_by_seed.py \
  --input .\data\train.jsonl \
  --output_dir .\data\splits \
  --seed 12345 \
  --train_ratio 0.8 \
  --image_op move \
  --image_dir .\data\train
~~~

注意：

- 如果两部分出现同名图片重叠，move 模式会被脚本保护并跳过图片处理。
- move 会改变源目录内容，不建议在首轮实验使用。

### 5.4 拆分并创建硬链接

~~~powershell
python .\split_jsonl_by_seed.py \
  --input .\data\train.jsonl \
  --output_dir .\data\splits \
  --seed 12345 \
  --image_op hardlink \
  --image_dir .\data\train
~~~

适用场景：

- 需要节省磁盘空间。
- 文件系统支持硬链接。

---

## 6. 日志怎么读

脚本运行中常见输出：

1. 未指定 seed，自动使用随机 seed=xxxx
2. 图片处理完成
3. part1 -> ok=xx, missing=xx, failed=xx
4. part2 -> ok=xx, missing=xx, failed=xx
5. 拆分完成

你重点看三个指标：

1. ok：成功处理数量。
2. missing：源目录缺失。
3. failed：复制/移动/硬链接失败。

---

## 7. 与前端的关系

前端 Make 页签里“启用数据拆分”功能，本质上走的是同类拆分流程。

如果你需要：

- 快速批量实验
- 保存命令历史
- 写自动化脚本

建议直接使用本脚本终端命令。

---

## 8. 常见问题与处理

### 8.1 报错：输入文件不存在

检查：

1. --input 路径是否正确。
2. 当前终端目录是否为项目根目录。

### 8.2 报错：train_ratio 必须在 (0, 1) 之间

处理：

1. 把 --train_ratio 改到 0 到 1 之间，如 0.8。
2. 不要传 0、1、负数或大于 1 的值。

### 8.3 图片处理被跳过

常见原因：

1. image_op 开启但未传 image_dir。
2. image_dir 路径不存在。
3. move 模式遇到两部分重叠图片。

### 8.4 图片失败数量很高

建议排查顺序：

1. 先改用 copy 模式复验。
2. 检查目标目录写权限。
3. 关注文件名大小写和子目录结构是否匹配。

---

## 9. PDF 化建议（方便你后续补充）

你后续可能会扩成 PDF，建议保留这个文档结构：

1. 目标说明
2. 参数说明
3. 命令模板
4. 排错手册

这样拆分后，读者可以先抄命令，再按问题定位。

当前环境未检测到 Pandoc 与 wkhtmltopdf。

如果你要快速导出 PDF：

1. 推荐先用 VS Code 的 Markdown PDF 扩展导出。
2. 终稿阶段再考虑 Pandoc 模板化排版。

---

## 10. 你可继续补充的内容

1. 你们团队固定 seed 规范。
2. 不同数据量对应的建议 ratio。
3. 图片同步策略（copy/move/hardlink）决策表。
4. 真实错误日志案例与处理结果。
5. 版本更新记录（参数变化、默认值变化）。
