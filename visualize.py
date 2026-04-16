import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from tqdm import tqdm

COLOR_MAP = {
    "title": (0, 0, 255),
    "paragraph": (255, 0, 0),
    "header": (0, 165, 255),
    "footer": (128, 128, 128),
    "image": (0, 255, 0),
    "chart": (255, 0, 255),
    "table": (255, 255, 0),
    "formula": (0, 255, 255),
    "default": (0, 255, 255),
}

FONT = cv2.FONT_HERSHEY_SIMPLEX
BBOX_PATTERN = re.compile(r'"(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)"')
CLASS_PATTERN = re.compile(r"(?:\bclass|\bsub_class)\s*=\s*\"(?P<class_name>[^\"]+)\"", re.IGNORECASE)

CLASS_NAME_MAP = {
    "line-chart": "chart",
    "bar-chart": "chart",
    "pie-chart": "chart",
    "img": "image",
    "photo": "image",
    "text": "paragraph",
}

#这个脚本支持single渲染和GT/PRED对比渲染两种模式


class ElementInfo:
    """保存变量相关信息"""

    def __init__(self, idx, tag_name, semantic_name, bbox):
        self.idx = idx
        self.tag_name = tag_name
        self.semantic_name = semantic_name
        self.bbox = bbox


class RenderSummary:
    """保存一次绘制的统计信息"""

    def __init__(self, total=0, invalid_json=0):
        self.total = total
        self.rendered = 0
        self.missing_image = 0
        self.missing_html = 0
        self.invalid_json = invalid_json
        self.failed_write = 0

    def to_dict(self):
        return {
            "total": self.total,
            "rendered": self.rendered,
            "missing_image": self.missing_image,
            "missing_html": self.missing_html,
            "invalid_json": self.invalid_json,
            "failed_write": self.failed_write,
        }


def read_image(image_path):
    """支持中文路径的图像读取"""
    #用fromfile+imdecode，避免中文路径读图失败
    try:
        data = np.fromfile(str(image_path), dtype=np.uint8)
        if data.size == 0:
            print(f"无法读取图像：{image_path}，文件不存在或为空。")
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        print(f"读取图像失败：{image_path}")
        return None


def write_image(output_path, image):
    """支持中文路径的图像写入"""
    #不带后缀时默认补.png
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.suffix:
            suffix = output_path.suffix
            target_path = str(output_path)
        else:
            suffix = ".png"
            target_path = str(output_path.with_suffix(suffix))

        ok, encoded = cv2.imencode(suffix, image)
        if not ok:
            print(f"图像编码失败：{output_path}")
            return False

        encoded.tofile(target_path)
        return True
    except Exception:
        return False


def infer_semantic_name(tag_name, attrs):
    """根据标签和属性推断语义类型"""
    tag_name = tag_name.lower()

    if tag_name == "h2":
        return "title"
    if tag_name == "p":
        return "paragraph"
    if tag_name in {"table", "tr", "td"}:
        return "table"

    class_match = CLASS_PATTERN.search(attrs)
    if class_match:
        class_text = class_match.group("class_name").lower().strip()
        mapped_name = CLASS_NAME_MAP.get(class_text, class_text)
        if mapped_name in COLOR_MAP:
            return mapped_name

    return "default"


def parse_html_elements(html_text):
    """解析带bbox的html标签"""
    #这里只抓开始标签和bbox，不做完整DOM解析
    element_list = []
    if not html_text:
        return element_list

    tag_pattern = re.compile(r"<([a-zA-Z][\w:-]*)([^>]*)>", re.IGNORECASE)
    for match in tag_pattern.finditer(html_text):
        tag_name = match.group(1)
        attrs = match.group(2)

        bbox_match = BBOX_PATTERN.search(attrs)
        if not bbox_match:
            continue
        x1, y1, x2, y2 = map(int, bbox_match.groups())
        bbox = (x1, y1, x2, y2)

        semantic_name = infer_semantic_name(tag_name, attrs)
        element_list.append(
            ElementInfo(
                idx=len(element_list),
                tag_name=tag_name,
                semantic_name=semantic_name,
                bbox=bbox,
            )
        )

    return element_list


def get_html_text(item, field_mode):
    """提取html信息"""
    #auto模式优先suffix，再回退answer
    if field_mode == "answer":
        return item.get("answer", "")
    if field_mode == "suffix":
        return item.get("suffix", "")
    return item.get("suffix", "") or item.get("answer", "") or ""


def load_jsonl_map(jsonl_path):
    """加载JSONL到图像映射"""
    #默认用image字段做key，后出现会覆盖先出现
    row_map = {}
    bad_count = 0

    with jsonl_path.open("r", encoding="utf-8") as file:
        for line_index, line in enumerate(file):
            if not line.strip():
                continue

            try:
                data = json.loads(line)
            except Exception:
                bad_count += 1
                print(f"JSON 解析失败，行号：{line_index}")
                continue

            image_name = data.get("image")
            if image_name:
                row_map[image_name] = data

    return row_map, bad_count


def draw_box_text(image, bbox, label_text, color, line_width, font_size):
    """绘制单个框和标签"""
    x1, y1, x2, y2 = bbox
    cv2.rectangle(image, (x1, y1), (x2, y2), color, line_width)

    (text_width, text_height), _ = cv2.getTextSize(label_text, FONT, font_size, 1)
    top_y = y1 - text_height - 6
    if top_y < 0:
        top_y = 0

    cv2.rectangle(image, (x1, top_y), (x1 + text_width + 6, y1), color, -1)
    cv2.putText(
        image,
        label_text,
        (x1 + 3, max(y1 - 4, text_height + 2)),
        FONT,
        font_size,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )


def draw_compare_title(image, title_text):
    """对比模式下绘制标题"""
    cv2.rectangle(image, (0, 0), (220, 40), (40, 40, 40), -1)
    cv2.putText(image, title_text, (10, 30), FONT, 0.8, (255, 255, 255), 1, cv2.LINE_AA)


def save_index_file(output_path, item_rows, summary, mode_name):
    """保存索引和统计信息"""
    payload = {
        "mode": mode_name,
        "summary": summary.to_dict(),
        "items": item_rows,
    }
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def show_result(summary, extra=None):
    """打印统计结果"""
    print("\n统计结果：")
    for key, value in summary.to_dict().items():
        print(f"{key}: {value}")

    if extra:
        for key, value in extra.items():
            print(f"{key}: {value}")


def run_single_mode(args):
    """处理single模式"""
    #single就是一份JSONL直接渲染出框图
    jsonl_path = Path(args.jsonl)
    image_dir = Path(args.image_dir)
    output_dir = Path(getattr(args, "output", getattr(args, "output_dir", "")))
    html_field = getattr(args, "html_field", "auto")
    draw_mode = getattr(args, "draw_mode", "semantic")
    font_size = getattr(args, "size", getattr(args, "big", 0.5))

    output_dir.mkdir(parents=True, exist_ok=True)

    row_map, bad_count = load_jsonl_map(jsonl_path)
    summary = RenderSummary(total=len(row_map), invalid_json=bad_count)

    image_keys = sorted(row_map.keys())
    if args.limit > 0:
        image_keys = image_keys[: args.limit]
        summary.total = len(image_keys)

    item_rows = []

    for index, image_name in enumerate(tqdm(image_keys, desc="single"), 1):
        row_data = row_map[image_name]
        html_text = get_html_text(row_data, html_field)
        if not html_text:
            summary.missing_html += 1
            continue

        image = read_image(image_dir / image_name)
        if image is None:
            summary.missing_image += 1
            continue

        element_list = parse_html_elements(html_text)
        #按元素逐个画框，标签文字可选语义名或编号
        for element in element_list:
            color = COLOR_MAP.get(element.semantic_name, COLOR_MAP["default"])
            if draw_mode == "id":
                title = f"{element.idx}:{element.semantic_name}"
            else:
                title = element.semantic_name
            draw_box_text(image, element.bbox, title, color, args.line, font_size)

        write_ok = write_image(output_dir / image_name, image)
        if not write_ok:
            summary.failed_write += 1
            continue

        summary.rendered += 1
        item_rows.append({
            "image": image_name,
            "elements": len(element_list),
            "source": jsonl_path.name,
        })

        if args.debug and index % 100 == 0:
            print(f"已处理 {index}/{len(image_keys)} 张图像")

    save_index_file(output_dir / "index.json", item_rows, summary, draw_mode)
    show_result(summary)


def run_compare_mode(args):
    """处理compare模式"""
    #compare会把GT和PRED并排画在同一张图上
    gt_jsonl_path = Path(args.gt_jsonl)
    pred_jsonl_path = Path(args.pred_jsonl)
    image_dir = Path(args.image_dir)
    output_dir = Path(getattr(args, "output", getattr(args, "output_dir", "")))

    gt_html_field = getattr(args, "gt_html_field", getattr(args, "html_field", "auto"))
    pred_html_field = getattr(args, "pred_html_field", getattr(args, "html_field", "auto"))
    draw_mode = getattr(args, "draw_mode", "id" if getattr(args, "show_id", False) else "semantic")
    font_size = getattr(args, "size", getattr(args, "big", 0.5))

    output_dir.mkdir(parents=True, exist_ok=True)

    gt_map, gt_bad = load_jsonl_map(gt_jsonl_path)
    pred_map, pred_bad = load_jsonl_map(pred_jsonl_path)

    #只处理两边都存在的图片键。
    common_keys = sorted(list(set(gt_map.keys()) & set(pred_map.keys())))

    summary = RenderSummary(total=len(common_keys), invalid_json=gt_bad + pred_bad)
    if args.limit > 0:
        common_keys = common_keys[: args.limit]
        summary.total = len(common_keys)

    mode_name = "id" if draw_mode == "id" else "semantic"
    item_rows = []

    for index, image_name in enumerate(tqdm(common_keys, desc="compare"), 1):
        gt_html_text = get_html_text(gt_map[image_name], gt_html_field)
        pred_html_text = get_html_text(pred_map[image_name], pred_html_field)
        if not gt_html_text or not pred_html_text:
            summary.missing_html += 1
            continue

        image = read_image(image_dir / image_name)
        if image is None:
            summary.missing_image += 1
            continue

        gt_elements = parse_html_elements(gt_html_text)
        pred_elements = parse_html_elements(pred_html_text)

        left_image = image.copy()
        right_image = image.copy()

        for element in gt_elements:
            color = COLOR_MAP.get(element.semantic_name, COLOR_MAP["default"])
            if mode_name == "id":
                title = f"{element.idx}:{element.semantic_name}"
            else:
                title = element.semantic_name
            draw_box_text(left_image, element.bbox, title, color, args.line, font_size)

        for element in pred_elements:
            color = COLOR_MAP.get(element.semantic_name, COLOR_MAP["default"])
            if mode_name == "id":
                title = f"{element.idx}:{element.semantic_name}"
            else:
                title = element.semantic_name
            draw_box_text(right_image, element.bbox, title, color, args.line, font_size)

        draw_compare_title(left_image, f"{image_name} GT:{len(gt_elements)}")
        draw_compare_title(right_image, f"{image_name} PRED:{len(pred_elements)}")

        #左右拼接后加分割线，肉眼更好对比
        merged = np.concatenate((left_image, right_image), axis=1)
        split_x = left_image.shape[1]
        cv2.line(merged, (split_x, 0), (split_x, merged.shape[0]), (40, 40, 40), 2)

        write_ok = write_image(output_dir / image_name, merged)
        if not write_ok:
            summary.failed_write += 1
            continue

        summary.rendered += 1
        item_rows.append({
            "image": image_name,
            "gt_elements": len(gt_elements),
            "pred_elements": len(pred_elements),
            "source": gt_jsonl_path.name + " & " + pred_jsonl_path.name,
        })

        if args.debug and index % 100 == 0:
            print(f"已处理 {index}/{len(common_keys)} 张图像")

    save_index_file(output_dir / "index.json", item_rows, summary, mode_name)
    show_result(
        summary,
        {
            "gt": gt_jsonl_path.name,
            "pred": pred_jsonl_path.name,
            "pair_total": len(common_keys),
        },
    )


def ask_input(message, default_value=""):
    """读取输入，支持默认值"""
    user_text = input(message).strip().lower()
    if user_text:
        return user_text
    return default_value


def run_menu_mode():
    """交互菜单入口"""
    #没传命令行参数时走这个交互菜单
    while True:
        print("\n===== 菜单 =====")
        print("1) 单文件语义渲染")
        print("2) 单文件编号渲染")
        print("3) GT/PRED 对比渲染")
        print("0) 退出")

        choice = ask_input("请选择：", "0")
        if choice == "0":
            print("程序已退出")
            return

        if choice in {"1", "2"}:
            temp_args = argparse.Namespace(
                jsonl=ask_input("请输入 JSONL 路径："),
                image_dir=ask_input("请输入图像目录："),
                output=ask_input("请输入输出目录："),
                html_field=ask_input("请输入 HTML 字段（answer/suffix，默认 suffix）：", "suffix"),
                draw_mode="semantic" if choice == "1" else "id",
                line=int(ask_input("请输入线宽（默认 2）：", "2")),
                big=float(ask_input("请输入字体大小（默认 0.6）：", "0.6")),
                debug=ask_input("是否开启调试模式（y/n，默认 n）：", "n") == "y",
            )
            run_single_mode(temp_args)
            continue

        if choice == "3":
            temp_args = argparse.Namespace(
                gt_jsonl=ask_input("请输入 GT JSONL 路径："),
                pred_jsonl=ask_input("请输入 PRED JSONL 路径："),
                image_dir=ask_input("请输入图像目录："),
                output=ask_input("请输入输出目录："),
                html_field=ask_input("请输入 HTML 字段（answer/suffix，默认 suffix）：", "suffix"),
                draw_mode="id",
                line=int(ask_input("请输入线宽（默认 2）：", "2")),
                big=float(ask_input("请输入字体大小（默认 0.6）：", "0.6")),
                debug=ask_input("是否开启调试模式（y/n，默认 n）：", "n") == "y",
            )
            run_compare_mode(temp_args)
            continue

        print("选项无效，请重新输入。")


def build_parser():
    """构建命令行参数"""
    #同时支持子命令模式和 --interactive模式。
    parser = argparse.ArgumentParser(description="简易可视化工具")
    parser.add_argument("--interactive", action="store_true", help="打开交互菜单")

    sub_parser = parser.add_subparsers(dest="cmd")

    single_parser = sub_parser.add_parser("single", help="单文件渲染")
    single_parser.add_argument("--jsonl", required=True)
    single_parser.add_argument("--image-dir", required=True)
    single_parser.add_argument("--output-dir", required=True)
    single_parser.add_argument("--draw-mode", choices=["semantic", "id"], default="semantic")
    single_parser.add_argument("--html-field", choices=["auto", "answer", "suffix"], default="auto")
    single_parser.add_argument("--limit", type=int, default=0)
    single_parser.add_argument("--line", type=int, default=2)
    single_parser.add_argument("--size", type=float, default=0.5)
    single_parser.add_argument("--debug", action="store_true")

    compare_parser = sub_parser.add_parser("compare", help="对比渲染")
    compare_parser.add_argument("--gt-jsonl", required=True)
    compare_parser.add_argument("--pred-jsonl", required=True)
    compare_parser.add_argument("--image-dir", required=True)
    compare_parser.add_argument("--output-dir", required=True)
    compare_parser.add_argument("--gt-html-field", choices=["auto", "answer", "suffix"], default="auto")
    compare_parser.add_argument("--pred-html-field", choices=["auto", "answer", "suffix"], default="auto")
    compare_parser.add_argument("--show-id", action="store_true")
    compare_parser.add_argument("--limit", type=int, default=0)
    compare_parser.add_argument("--line", type=int, default=2)
    compare_parser.add_argument("--size", type=float, default=0.5)
    compare_parser.add_argument("--debug", action="store_true")

    return parser


def main():
    """主入口"""
    parser = build_parser()

    #无参数时直接进入菜单模式
    if len(sys.argv) == 1:
        run_menu_mode()
        return

    args = parser.parse_args()

    if args.interactive:
        run_menu_mode()
        return

    if args.cmd == "single":
        run_single_mode(args)
        return

    if args.cmd == "compare":
        run_compare_mode(args)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
