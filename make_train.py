import argparse
import json
import random
import shutil
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import tkinter as tk
from tkinter import simpledialog

FONT = cv2.FONT_HERSHEY_SIMPLEX

#这个脚本负责人工框选标注，并把结果写成 JSONL。


def build_argument_parser():
    """输入行中的所有参数及说明"""
    parser = argparse.ArgumentParser(description="标注训练数据")
    parser.add_argument("--input", default="data/train", help="图像文件夹路径")
    parser.add_argument("--output", default="data/train.jsonl", help="输出 JSONL 文件路径")
    parser.add_argument("--prefix", default="QwenVL HTML", help="prefix 字段内容")
    parser.add_argument("--append", action="store_false", help="是否为追加模式，默认启用追加")
    parser.add_argument("--skip", action="store_false", help="是否跳过已存在文件，默认启用跳过")
    parser.add_argument("--save_visualize", action="store_true", help="是否保存可视化结果")
    parser.add_argument("--visualize_path", default="data/visualize", help="可视化输出目录")

    #下面这组参数是拆分功能相关的。
    parser.add_argument("--split", action="store_true", help="标注完成后按随机种子拆分")
    parser.add_argument("--split_seed", type=int, default=-1, help="拆分随机种子，-1 表示随机")
    parser.add_argument("--split_ratio", type=float, default=0.8, help="第一部分比例，默认 0.8")
    parser.add_argument("--split_part1_name", default="train", help="第一部分文件名后缀")
    parser.add_argument("--split_part2_name", default="eval", help="第二部分文件名后缀")
    parser.add_argument("--split_output_dir", default="", help="拆分输出目录，默认使用 output 同级目录下的 splits")

    #如果要按拆分结果同步图片，用这组参数。
    parser.add_argument("--split_copy_images", action="store_true", help="拆分后是否复制图像")
    parser.add_argument("--split_image_dir", default="", help="拆分复制时的图像源目录")
    parser.add_argument("--split_part1_img_dir", default="", help="第一部分图像目录（可选）")
    parser.add_argument("--split_part2_img_dir", default="", help="第二部分图像目录（可选）")

    parser.add_argument("--debug", action="store_true", help="是否启用调试模式")
    return parser


def read_jsonl_lines(path):
    """读取josnl文件"""
    #读 JSONL 时顺手去掉空行。
    rows = []
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            text = line.strip()
            if text:
                rows.append(text)
    return rows


def write_jsonl_lines(path, rows):
    """写入jsonl文件"""
    #统一一行一个 JSON 字符串。
    with open(path, "w", encoding="utf-8") as file:
        for row in rows:
            file.write(row + "\n")


def get_image_names_from_rows(rows):
    """从rows中获取图像文件和坏行数"""
    #这里只提 image 字段，坏行只统计不抛异常。
    image_names = []
    bad_count = 0

    for row in rows:
        try:
            data = json.loads(row)
        except Exception:
            bad_count += 1
            continue

        image_name = data.get("image")
        if image_name:
            image_names.append(image_name)

    #去重但保持原顺序，后面复制图片更稳
    return list(dict.fromkeys(image_names)), bad_count


def copy_image_files(image_names, source_dir, target_dir):
    """复制图像文件，统计结果"""
    #目标目录不存在就先创建
    target_dir.mkdir(parents=True, exist_ok=True)

    stats = {
        "total": len(image_names),
        "ok": 0,
        "missing": 0,
        "failed": 0,
    }

    for image_name in image_names:
        source_path = source_dir / image_name
        target_path = target_dir / image_name

        if not source_path.exists():
            stats["missing"] += 1
            continue

        target_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            shutil.copy2(source_path, target_path)
            stats["ok"] += 1
        except Exception:
            stats["failed"] += 1

    return stats


def split_jsonl_by_seed(
    src,
    out_dir,
    seed,
    ratio,
    part1_name="train",
    part2_name="eval",
    split_copy_images=False,
    split_image_dir="",
    split_part1_img_dir="",
    split_part2_img_dir="",
):
    """指定种子分割jsonl文件并复制图像"""
    #拆分逻辑和独立脚本保持一致，便于两边复现
    rows = read_jsonl_lines(src)
    total_count = len(rows)
    if total_count == 0:
        print("拆分失败：输出文件为空。")
        return

    if seed is None or int(seed) < 0:
        # 小注：seed 小于 0 时自动生成一个随机值。
        seed = random.SystemRandom().randint(1, 2147483647)
        print(f"未指定拆分种子，系统随机使用 seed={seed}")

    index_list = list(range(total_count))
    randomizer = random.Random(seed)
    # 小注：固定 seed 打乱，拆分就可复现。
    randomizer.shuffle(index_list)

    cut_index = int(total_count * ratio)
    part1_index = index_list[:cut_index]
    part2_index = index_list[cut_index:]

    part1_rows = [rows[idx] for idx in part1_index]
    part2_rows = [rows[idx] for idx in part2_index]

    stem = src.stem
    part1_file = out_dir / f"{stem}_{part1_name}_seed{seed}.jsonl"
    part2_file = out_dir / f"{stem}_{part2_name}_seed{seed}.jsonl"
    meta_file = out_dir / f"{stem}_split_seed{seed}.json"

    write_jsonl_lines(part1_file, part1_rows)
    write_jsonl_lines(part2_file, part2_rows)

    image_copy_info = {
        "enabled": False,
        "mode": "copy" if split_copy_images else "none",
    }

    if split_copy_images:
        if not split_image_dir:
            print("已启用 split_copy_images，但未提供 split_image_dir，已跳过图像复制。")
        else:
            source_image_dir = Path(split_image_dir)
            if not source_image_dir.exists():
                print("split_image_dir 不存在，已跳过图像复制：", source_image_dir)
            else:
                part1_names, part1_bad = get_image_names_from_rows(part1_rows)
                part2_names, part2_bad = get_image_names_from_rows(part2_rows)

                part1_image_dir = (
                    Path(split_part1_img_dir)
                    if split_part1_img_dir
                    else out_dir / f"{stem}_{part1_name}_seed{seed}_images"
                )
                part2_image_dir = (
                    Path(split_part2_img_dir)
                    if split_part2_img_dir
                    else out_dir / f"{stem}_{part2_name}_seed{seed}_images"
                )

                part1_copy_stats = copy_image_files(part1_names, source_image_dir, part1_image_dir)
                part2_copy_stats = copy_image_files(part2_names, source_image_dir, part2_image_dir)

                image_copy_info = {
                    "enabled": True,
                    "mode": "copy",
                    "image_dir": str(source_image_dir),
                    "part1_img_dir": str(part1_image_dir),
                    "part2_img_dir": str(part2_image_dir),
                    "part1_parse_bad": part1_bad,
                    "part2_parse_bad": part2_bad,
                    "part1_sync": part1_copy_stats,
                    "part2_sync": part2_copy_stats,
                }

                print("图像复制完成")
                print("part1 图像目录:", part1_image_dir)
                print("part2 图像目录:", part2_image_dir)
                print(
                    f"part1 成功={part1_copy_stats['ok']}, 缺失={part1_copy_stats['missing']}, 失败={part1_copy_stats['failed']}"
                )
                print(
                    f"part2 -> 成功={part2_copy_stats['ok']}, 缺失={part2_copy_stats['missing']}, 失败={part2_copy_stats['failed']}"
                )

    # 把拆分元信息保存下来
    meta_info = {
        "input": str(src),
        "seed": seed,
        "train_ratio": ratio,
        "total": total_count,
        "part1_name": part1_name,
        "part2_name": part2_name,
        "part1_count": len(part1_rows),
        "part2_count": len(part2_rows),
        "part1_file": part1_file.name,
        "part2_file": part2_file.name,
        "image_sync": image_copy_info,
    }

    with open(meta_file, "w", encoding="utf-8") as file:
        json.dump(meta_info, file, ensure_ascii=False, indent=2)

    print("\n拆分完成")
    print("part1:", part1_file)
    print("part2:", part2_file)
    print("meta :", meta_file)
    print(f"seed={seed}, total={total_count}, {part1_name}={len(part1_rows)}, {part2_name}={len(part2_rows)}")


def is_image(file_name):
    """检查图片格式"""
    return file_name.lower().endswith((".jpg", ".jpeg", ".png"))


def load_done_images(jsonl_file):
    """从JSONL文件中读取已完成的图像"""
    #跳过模式会用到这个集合
    done_images = set()
    if not jsonl_file.exists():
        return done_images

    with open(jsonl_file, "r", encoding="utf-8") as file:
        for line in file:
            text = line.strip()
            if not text:
                continue

            try:
                data = json.loads(text)
                image_name = data.get("image")
                if image_name:
                    done_images.add(image_name)
            except Exception:
                continue

    return done_images


def read_image_file(image_path):
    """读取图像，支持中文名"""
    try:
        data = np.fromfile(image_path, dtype=np.uint8)
    except Exception:
        print(f"无法读取图像：{image_path}")
        return None

    if data is None:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def write_image_file(save_path, image):
    """写入图像，支持中文名"""
    try:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        suffix = save_path.suffix if save_path.suffix else ".jpg"
        ok, encoded = cv2.imencode(suffix, image)
        if not ok:
            return False

        encoded.tofile(save_path)
        return True
    except Exception:
        print(f"无法写入图像：{save_path}")
        return False


def ask_text_by_gui(message, title="标注输入"):
    """此那个gui中获取输入文本"""
    #弹一个简单输入框，取消时返回空串
    root = tk.Tk()
    root.withdraw()
    value = simpledialog.askstring(title, message, parent=root)
    root.destroy()
    return (value or "").strip()


def input_tag_value():
    """Input tag name for one box."""
    #当前先限制在小范围标签，减少错误标注
    tag_options = ["div", "h2", "p"]

    while True:
        tag_value = ask_text_by_gui("请输入标签（div/h2/p）：", "标签输入")

        if not tag_value:
            tag_value = "div"

        if tag_value in tag_options:
            return tag_value

        print("标签不能为空，且必须在预设列表中。")


def input_text_value(class_name, tag_name):
    """输入文本信息"""
    #image类型通常不需要文字内容
    if class_name == "image" and tag_name == "div":
        return ""

    return ask_text_by_gui("请输入文本内容（可留空）：", "文本输入")


def input_class_value(tag_name):
    """输入class属性"""
    if tag_name != "div":
        return ""

    return ask_text_by_gui("请输入 class 属性值（如 image/table，可留空）：", "Class 输入")


def draw_preview_box(image, text, x1, y1, x2, y2):
    """对于完成的图片，预览图上进行绘制"""
    cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 2)
    cv2.putText(image, text, (x1, max(y1 - 5, 15)), FONT, 0.5, (0, 255, 0), 2, cv2.LINE_AA)


def make_single_image(image, window_name, debug=False):
    """标注单张图片"""
    #每次框选都会产出一段HTML标签
    current_image = image.copy()
    html_parts = []
    tag_keys = []

    while True:
        #用户按Esc或框选无效就结束当前图
        x, y, w, h = cv2.selectROI(window_name, current_image, fromCenter=False, showCrosshair=True)
        if w <= 0 or h <= 0:
            break

        x1 = int(x)
        y1 = int(y)
        x2 = int(x + w)
        y2 = int(y + h)

        tag_name = input_tag_value()
        class_name = input_class_value(tag_name)
        text_value = input_text_value(class_name, tag_name)

        attrs = f'class="{class_name}"' if class_name else ""
        html_line = f'<{tag_name} {attrs} data-bbox= "{x1},{y1},{x2},{y2}">{text_value}</{tag_name}>'
        html_parts.append(html_line)
        tag_keys.append(f"{tag_name}.{class_name}" if class_name else tag_name)

        draw_preview_box(current_image, f"{tag_name}_{len(html_parts) - 1}", x1, y1, x2, y2)

        print(f"已标注：{html_line}")
        if debug:
            print(f"html: {''.join(html_parts)}, count: {len(html_parts)}")

    return html_parts, tag_keys, current_image


def main():
    """主函数，包含逻辑结构和流程"""
    args = build_argument_parser().parse_args()

    input_dir = Path(args.input)
    output_jsonl = Path(args.output)

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)

    if not input_dir.exists():
        print(f"输入目录不存在：{input_dir}")
        return

    image_name_list = sorted([
        item.name
        for item in input_dir.iterdir()
        if item.is_file() and is_image(item.name)
    ])

    done_images = set()
    if args.skip:
        #开启skip时，已写过的图不再重复标注
        done_images = load_done_images(output_jsonl)

    write_mode = "a" if args.append else "w"

    run_stats = {
        "total_image": len(image_name_list),
        "already_done": 0,
        "skipped": 0,
        "failed_img": 0,
    }
    tag_counter = Counter()

    cv2.namedWindow("window", cv2.WINDOW_NORMAL)

    with open(output_jsonl, write_mode, encoding="utf-8") as out_file:
        for idx, image_name in enumerate(image_name_list, 1):
            if image_name in done_images:
                run_stats["already_done"] += 1
                run_stats["skipped"] += 1
                continue

            image_path = input_dir / image_name
            image_data = read_image_file(image_path)
            if image_data is None:
                run_stats["failed_img"] += 1
                continue

            print(f"当前图像：{image_name} ({idx}/{run_stats['total_image']})")
            print("\n操作说明：")
            print("拖动鼠标进行框选")
            print("按 Enter 键确认框选")
            print("按 Esc 键结束当前图像")

            html_parts, tag_keys, preview_image = make_single_image(
                image_data,
                "window",
                args.debug,
            )

            if len(html_parts) == 0:
                print(f"未标注任何内容，已跳过图像：{image_name}")
                run_stats["skipped"] += 1
                continue

            body_html = "<body>" + "".join(html_parts) + "</body>"
            row_data = {
                "image": image_name,
                "prefix": args.prefix,
                "suffix": body_html,
            }

            out_file.write(json.dumps(row_data, ensure_ascii=False) + "\n")
            #每张图写完就flush，避免意外中断
            out_file.flush()

            run_stats["already_done"] += 1
            tag_counter.update(tag_keys)
            print(f"已写入 JSONL：{image_name}（{len(html_parts)} 个标签）")

            if args.save_visualize:
                visualize_output = Path(args.visualize_path) / image_name
                save_ok = write_image_file(visualize_output, preview_image)
                if not save_ok and args.debug:
                    print(f"可视化结果保存失败：{visualize_output}")

    cv2.destroyAllWindows()

    print("\n任务完成")
    for key, value in run_stats.items():
        print(f"{key}: {value}")

    print("\n标签统计")
    for key, value in tag_counter.items():
        print(f"{key}: {value}")

    if args.split:
        #标注结束后可选再跑一遍数据拆分
        if args.split_ratio <= 0 or args.split_ratio >= 1:
            print("拆分比例必须在 (0, 1) 区间，已跳过拆分。")
            return

        split_output = Path(args.split_output_dir) if args.split_output_dir else (output_jsonl.parent / "splits")
        split_output.mkdir(parents=True, exist_ok=True)

        split_jsonl_by_seed(
            output_jsonl,
            split_output,
            args.split_seed,
            args.split_ratio,
            args.split_part1_name,
            args.split_part2_name,
            args.split_copy_images,
            args.split_image_dir,
            args.split_part1_img_dir,
            args.split_part2_img_dir,
        )


if __name__ == "__main__":
    main()
