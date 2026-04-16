import argparse
import json
import re
from collections import defaultdict
from bs4 import BeautifulSoup
import numpy as np
from difflib import SequenceMatcher
from scipy.optimize import linear_sum_assignment
from pathlib import Path

# 小注：这个脚本主要做布局关系评估，输入是 GT 和预测的 JSONL。

def gain_bbox(b):
    """获取当前bbox"""
    if not b:
        return None
    #这里把字符串里的数字都抠出来，兼容逗号和空格两种写法
    temp = re.findall(r"-?\d+",str(b).replace(","," "))
    if len(temp) < 4:
        return None
    
    x1,y1,x2,y2 = map(int,temp[:4])
    if x1 > x2:
        x1,x2 = x2,x1
    if y1 > y2:
        y1,y2 = y2,y1
    return x1,y1,x2,y2

def gain_html_elements(html_string):
    """ 获取当前html中的各种信息"""
    if not isinstance(html_string, str) or not html_string.strip():
        return []

    # 只关心带 bbox 的标签，别的信息先不参与计算
    temp = BeautifulSoup(html_string, "html.parser")
    out = []

    for i,tag in enumerate(temp.find_all(True)):
        b = tag.get("data-bbox") or tag.get("db")
        temp_bbox = gain_bbox(b)
        if temp_bbox is None:
            continue

        x1,y1,x2,y2 = temp_bbox
        out.append(
            {
                "id":i,
                "tag": tag.name,
                "bbox": [x1,y1,x2,y2],
                "text": tag.get_text(" ",strip=True),
                "center": [(x1+x2)/2,(y1+y2)/2]
            }
        )
    
    return out

def hungarian_algorithm(gt,pred,min_score = 0.2,tag_penalty = 0.2):
    """ 核心匈牙利算法"""
    #先构造代价矩阵，再做最优匹配
    temp = np.zeros((len(gt),len(pred)),dtype = np.float32)

    for i,g in enumerate(gt):
        for j,p in enumerate(pred):
            a = SequenceMatcher(None,g["text"],p["text"]).ratio()
            b = 0.0 if g["tag"] == p["tag"] else float(tag_penalty)
            temp[i,j] = (1.0 - a) + b

    gt_id, pred_id = linear_sum_assignment(temp)

    mp = {}
    for gi,pj in zip(gt_id,pred_id):
        score = 1.0 - float(temp[gi,pj])
        if score >= min_score:
            mp[gi] = pj

    return mp

def des_relation(e1,e2,contain_judge = 10,row_jusge = 0.6):
    """ 判断元素之间的关系"""

    #关系一共四类，上下、左右、包含、同行
    rel = set()
    rel.add("up" if e1["center"][1] < e2["center"][1] else "down")
    rel.add("left" if e1["center"][0] < e2["center"][0] else "right")

    e1x1,e1y1,e1x2,e1y2 = e1["bbox"]
    e2x1,e2y1,e2x2,e2y2 = e2["bbox"]
    if e1x1 <= e2x1 and e1y1 <= e2y1 and e1x2 >= e2x2 and e1y2 >= e2y2:
        rel.add("contain")
    temp = max(0,min(e1y2,e2y2) - max(e1y1,e2y1))
    a = min(e1y2-e1y1,e2y2-e2y1)
    if a > 0 and temp > contain_judge and temp / a > row_jusge:
        rel.add("row")

    return rel

def update_relation(status,rel1,rel2):
    """更新元素统计"""
    #如果GT有这类关系，就记total，预测命中记correct
    for k in ("up","down"):
        if k in rel1:
            status["up_down"]["total"] += 1
            if k in rel2:
                status["up_down"]["correct"] += 1
    
    for k in ("left","right"):
        if k in rel1:
            status["left_right"]["total"] += 1
            if k in rel2:
                status["left_right"]["correct"] += 1

    if "contain" in rel1:
        status["contain"]["total"] += 1
        if "contain" in rel2:
            status["contain"]["correct"] += 1

    if "row" in rel1:
        status["row"]["total"] += 1
        if "row" in rel2:
            status["row"]["correct"] += 1

def evaluate(
        gt_map,
        pred_map,
        min_score = 0.2, 
        tag_penalty = 0.2,
        contain_judge = 10,
        row_judge = 0.6    
    ):
    """ 核心评测函数"""
    #status 里按关系类型统计命中率
    status = defaultdict(lambda: {"correct": 0, "total": 0})

    n1 = 0
    n2 = 0

    for(img,gt_html) in gt_map.items():
        if img not in pred_map:
            continue

        n2 += 1

        a = gain_html_elements(gt_html)
        b = gain_html_elements(pred_map[img])
        if not a or not b:
            continue

        mp = hungarian_algorithm(a, b, min_score, tag_penalty=tag_penalty)
        n1 += 1

        # 小注：只比较能成功匹配上的元素对。
        for i in range(len(a)):
            for j in range(len(a)):
                if i == j:
                    continue
                if i not in mp or j not in mp:
                    continue
                gt_rela = des_relation(a[i],a[j],contain_judge,row_judge)
                pred_rela = des_relation(b[mp[i]],b[mp[j]],contain_judge,row_judge)
                update_relation(status,gt_rela,pred_rela)

        if n1 % 10 == 0:
            print(f"已评估图片数: {n1}")

    up_down = status["up_down"]["correct"] / status["up_down"]["total"] if status["up_down"]["total"] > 0 else 0.0
    left_right = status["left_right"]["correct"] / status["left_right"]["total"] if status["left_right"]["total"] > 0 else 0.0
    contain = status["contain"]["correct"] / status["contain"]["total"] if status["contain"]["total"] > 0 else 0.0
    row = status["row"]["correct"] / status["row"]["total"] if status["row"]["total"] > 0 else 0.0

    #四项平均作为最终分数
    src = 0.25*(up_down + left_right + contain + row)

    summary = {
        "image_in_gt":len(gt_map),
        "gt_image_in_pred":n2,
        "evaluated_image": n1,
        "up_down":{
            "correct": status["up_down"]["correct"],
            "total": status["up_down"]["total"],
            "accuracy": up_down
        },
        "left_right":{
            "correct": status["left_right"]["correct"],
            "total": status["left_right"]["total"],
            "accuracy": left_right
        },
        "contain":{
            "correct": status["contain"]["correct"],
            "total": status["contain"]["total"],
            "accuracy": contain
        },
        "row":{
            "correct": status["row"]["correct"],
            "total": status["row"]["total"],
            "accuracy": row
        },
        "src": src
    }

    return summary


def load_json(path,field_mode = "auto"):
    """加载jsonl文件"""
    #auto模式优先suffix，没有再回退到answer
    a ={}
    bad = 0
    with open(path,"r",encoding="utf-8")as f:
        for line in f:
            if not line.strip():
                continue

            try:
                temp = json.loads(line)
                k = temp.get("image")
                if not k:
                    continue

                if field_mode == "auto":
                    v = temp.get("suffix") or temp.get("answer") or ""
                elif field_mode == "answer":
                    v = temp.get("answer","")
                else:
                    v = temp.get("suffix","")

                a[k] = v
            except:
                bad += 1
                print(f"{line}有问题，已跳过")
                continue

    return a, bad



def print_summary(summary):
    """ 打印结果"""
    #格式尽量固定
    print("评估结果：")
    print(f"图片总数（GT）: {summary['image_in_gt']}")
    print(f"图片总数（Pred）: {summary['gt_image_in_pred']}")
    print(f"评估图片数: {summary['evaluated_image']}")
    print(f"SRC: {summary['src']:.4f}")
    for k in["up_down","left_right","contain","row"]:
        print(f"{k} - 正确: {summary[k]['correct']}, 总数: {summary[k]['total']}, 准确率: {summary[k]['accuracy']:.4f}")

def main():
    """ 主函数，实现调用逻辑"""
    #参数都给了默认值，直接跑也能出结果
    p = argparse.ArgumentParser()
    p.add_argument("--gt_path", default="data/train.jsonl", help="GT文件路径")
    p.add_argument("--pred_path", default="data/pred.jsonl", help="预测文件路径")

    p.add_argument("--gt_mode",choices = ["auto","suffix","answer"],default="auto",help = "GT文件中HTML内容所在字段，默认为自动识别")
    p.add_argument("--pred_mode",choices = ["auto","suffix","answer"],default="auto",help = "预测文件中HTML内容所在字段，默认为自动识别")

    p.add_argument("--min_score",type = float,default=0.2,help = "匹配的最小分数，默认0.2")
    p.add_argument("--tag_penalty",type = float,default=0.2,help = "标签不匹配的惩罚分数，默认0.2")
    p.add_argument("--contain_judge",type = int,default=10,help = "判断包含关系的交集阈值，默认10像素")
    p.add_argument("--row_judge",type = float,default=0.6,help = "判断同行关系的交集占比阈值，默认0.6")
    p.add_argument("--save_result",default="",help = "是否保存评估结果到文件，默认不保存")

    a= p.parse_args()

    #文件校验放前面，避免后面一串连锁报错
    if not Path(a.gt_path).exists():
        print(f"GT文件不存在: {a.gt_path}")
        return
    if not Path(a.pred_path).exists():
        print(f"预测文件不存在: {a.pred_path}")
        return

    gt_map,bad1 = load_json(a.gt_path,a.gt_mode)
    pred_map,bad2 = load_json(a.pred_path,a.pred_mode)

    r = evaluate(gt_map,pred_map,a.min_score,a.tag_penalty,a.contain_judge,a.row_judge)

    print_summary(r)

    if a.save_result:
        out = Path(a.save_result)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out,"w",encoding="utf-8") as f:
            json.dump(r,f,ensure_ascii=False,indent=4)
        print(f"评估结果已保存到{a.save_result}")

if __name__ == "__main__":
    main()