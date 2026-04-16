import argparse
import json
import os
import random
import shutil
from pathlib import Path


#这个脚本按 seed 拆分 JSONL，并可选同步图片。


def build_parser():
    p = argparse.ArgumentParser(description="按随机种子拆分 JSONL 数据集")
    p.add_argument("--input", required=True, help="输入 JSONL 文件路径")
    p.add_argument("--output_dir", default="", help="输出目录，默认跟输入文件同目录")
    p.add_argument("--seed", type=int, default=-1, help="随机种子，默认 -1 表示随机")
    p.add_argument("--train_ratio", type=float, default=0.8, help="训练集比例，默认 0.8")
    p.add_argument("--part1_name", default="train", help="第一部分名字，默认 train")
    p.add_argument("--part2_name", default="eval", help="第二部分名字，默认 eval")
    p.add_argument("--image_dir", default="", help="图片目录（可选）")
    p.add_argument("--image_op", choices=["none", "copy", "move", "hardlink"], default="none", help="图片处理方式")
    p.add_argument("--part1_img_dir", default="", help="part1 图片输出目录（可选）")
    p.add_argument("--part2_img_dir", default="", help="part2 图片输出目录（可选）")
    return p


def read_lines(path):
    #读文件时顺手过滤空行，后面处理更省事
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            rows.append(s)
    return rows


def write_lines(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for x in rows:
            f.write(x + "\n")


def parse_image_names(rows):
    #这里只拿image字段，坏行单独计数
    names = []
    bad = 0
    for line in rows:
        try:
            d = json.loads(line)
        except Exception:
            bad += 1
            continue
        img = d.get("image")
        if img:
            names.append(img)

    #去重但保序，避免重复复制同一张图
    uniq = list(dict.fromkeys(names))
    return uniq, bad


def sync_images(names, src_dir, dst_dir, mode):
    #统一一个同步函数，copy/move/hardlink共用逻辑。
    dst_dir.mkdir(parents=True, exist_ok=True)

    st = {
        "total": len(names),
        "ok": 0,
        "missing": 0,
        "failed": 0,
    }

    for n in names:
        s = src_dir / n
        d = dst_dir / n

        if not s.exists():
            st["missing"] += 1
            continue

        d.parent.mkdir(parents=True, exist_ok=True)

        try:
            if d.exists():
                d.unlink()

            if mode == "copy":
                shutil.copy2(s, d)
            elif mode == "move":
                shutil.move(str(s), str(d))
            elif mode == "hardlink":
                os.link(str(s), str(d))

            st["ok"] += 1
        except Exception:
            st["failed"] += 1

    return st


def main():
    args = build_parser().parse_args()

    #先做基础参数校验，不合法就直接返回。
    in_path = Path(args.input)
    if not in_path.exists():
        print("输入文件不存在:", in_path)
        return

    if args.train_ratio <= 0 or args.train_ratio >= 1:
        print("train_ratio 必须在 (0, 1) 之间")
        return

    out_dir = Path(args.output_dir) if args.output_dir else in_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = read_lines(in_path)
    total = len(rows)
    if total == 0:
        print("输入文件为空，无法拆分")
        return

    seed = args.seed
    if seed < 0:
        #seed传-1就自动生成一个随机种子。
        seed = random.SystemRandom().randint(1, 2147483647)
        print(f"未指定seed，自动使用随机seed={seed}")

    idx = list(range(total))
    r = random.Random(seed)
    #用固定seed打乱，结果可复现
    r.shuffle(idx)

    cut = int(total * args.train_ratio)
    idx_1 = idx[:cut]
    idx_2 = idx[cut:]

    part1 = [rows[i] for i in idx_1]
    part2 = [rows[i] for i in idx_2]

    stem = in_path.stem
    p1 = out_dir / f"{stem}_{args.part1_name}_seed{seed}.jsonl"
    p2 = out_dir / f"{stem}_{args.part2_name}_seed{seed}.jsonl"
    meta = out_dir / f"{stem}_split_seed{seed}.json"

    write_lines(p1, part1)
    write_lines(p2, part2)

    image_info = {
        "enabled": False,
        "image_op": args.image_op,
    }

    if args.image_op != "none":
        if not args.image_dir:
            print("image_op已开启，但未传image_dir，跳过图片处理")
        else:
            src_img_dir = Path(args.image_dir)
            if not src_img_dir.exists():
                print("图片目录不存在，跳过图片处理:", src_img_dir)
            else:
                n1, bad1 = parse_image_names(part1)
                n2, bad2 = parse_image_names(part2)

                overlap = set(n1) & set(n2)
                if args.image_op == "move" and overlap:
                    #move模式不能处理重叠图片，不然第二次会找不到源文件
                    print(f"检测到 {len(overlap)} 张图片在两部分都出现，move 不适用，跳过图片处理")
                else:
                    p1_img_dir = Path(args.part1_img_dir) if args.part1_img_dir else out_dir / f"{stem}_{args.part1_name}_seed{seed}_images"
                    p2_img_dir = Path(args.part2_img_dir) if args.part2_img_dir else out_dir / f"{stem}_{args.part2_name}_seed{seed}_images"

                    st1 = sync_images(n1, src_img_dir, p1_img_dir, args.image_op)
                    st2 = sync_images(n2, src_img_dir, p2_img_dir, args.image_op)

                    image_info = {
                        "enabled": True,
                        "image_op": args.image_op,
                        "image_dir": str(src_img_dir),
                        "part1_img_dir": str(p1_img_dir),
                        "part2_img_dir": str(p2_img_dir),
                        "part1_parse_bad": bad1,
                        "part2_parse_bad": bad2,
                        "part1_sync": st1,
                        "part2_sync": st2,
                    }

                    print("图片处理完成")
                    print("part1_img:", p1_img_dir)
                    print("part2_img:", p2_img_dir)
                    print(f"part1 -> ok={st1['ok']}, missing={st1['missing']}, failed={st1['failed']}")
                    print(f"part2 -> ok={st2['ok']}, missing={st2['missing']}, failed={st2['failed']}")

    #把拆分信息落盘，方便后续复现和回溯
    info = {
        "input": str(in_path),
        "seed": seed,
        "train_ratio": args.train_ratio,
        "total": total,
        "part1_name": args.part1_name,
        "part2_name": args.part2_name,
        "part1_count": len(part1),
        "part2_count": len(part2),
        "part1_file": p1.name,
        "part2_file": p2.name,
        "image_sync": image_info,
    }
    with open(meta, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    print("拆分完成")
    print("part1:", p1)
    print("part2:", p2)
    print("meta :", meta)
    print(f"seed={seed}, total={total}, {args.part1_name}={len(part1)}, {args.part2_name}={len(part2)}")


if __name__ == "__main__":
    main()
