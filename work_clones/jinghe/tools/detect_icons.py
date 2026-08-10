"""自动检测合成图中各个图标的边界框坐标。

扫描图片中非白色/非透明像素的聚集区域，输出每个区域的裁剪坐标。
"""

from PIL import Image
import os

SRC = r"G:\60 AllProgram\02 program\0001ICO图\Gemini_Generated_Image_27le9x27le9x27le.png"


def detect_regions(img, threshold=230, min_gap=30):
    """检测图片中的非白色区域。
    
    思路：逐列扫描找 x 方向的内容段，再对每段逐行扫描找 y 方向的内容段。
    """
    w, h = img.size
    pixels = img.load()

    def is_content(x, y):
        """判断像素是否有内容（非白色且非透明）。"""
        r, g, b, a = pixels[x, y]
        if a < 30:  # 几乎透明
            return False
        if r > threshold and g > threshold and b > threshold:
            return False
        return True

    # 找每列是否有内容
    col_has_content = []
    for x in range(w):
        has = False
        for y in range(0, h, 4):  # 每 4 行采样一次加速
            if is_content(x, y):
                has = True
                break
        col_has_content.append(has)

    # 找 x 方向的连续区间
    x_ranges = []
    in_range = False
    start = 0
    for x in range(w):
        if col_has_content[x] and not in_range:
            start = x
            in_range = True
        elif not col_has_content[x] and in_range:
            x_ranges.append((start, x))
            in_range = False
    if in_range:
        x_ranges.append((start, w))

    # 合并间距小于 min_gap 的区间
    merged_x = []
    for r in x_ranges:
        if merged_x and r[0] - merged_x[-1][1] < min_gap:
            merged_x[-1] = (merged_x[-1][0], r[1])
        else:
            merged_x.append(r)

    # 对每个 x 区间，找 y 方向的子区间
    regions = []
    for x_start, x_end in merged_x:
        row_has_content = []
        for y in range(h):
            has = False
            for x in range(x_start, x_end, 4):
                if is_content(x, y):
                    has = True
                    break
            row_has_content.append(has)

        y_ranges = []
        in_range = False
        start = 0
        for y in range(h):
            if row_has_content[y] and not in_range:
                start = y
                in_range = True
            elif not row_has_content[y] and in_range:
                y_ranges.append((start, y))
                in_range = False
        if in_range:
            y_ranges.append((start, h))

        # 合并 y 方向小间距
        merged_y = []
        for r in y_ranges:
            if merged_y and r[0] - merged_y[-1][1] < min_gap:
                merged_y[-1] = (merged_y[-1][0], r[1])
            else:
                merged_y.append(r)

        for y_start, y_end in merged_y:
            regions.append((x_start, y_start, x_end, y_end))

    return regions


def main():
    if not os.path.exists(SRC):
        print(f"找不到: {SRC}")
        return

    img = Image.open(SRC).convert("RGBA")
    print(f"图片尺寸: {img.size[0]}x{img.size[1]}")
    print("正在检测图标区域...")

    regions = detect_regions(img)
    print(f"\n检测到 {len(regions)} 个区域：\n")
    for i, (x1, y1, x2, y2) in enumerate(regions):
        w = x2 - x1
        h = y2 - y1
        print(f"  区域 {i+1}: 左上({x1}, {y1}) 右下({x2}, {y2})  尺寸 {w}x{h}")

    print("\n请对照图片确认哪个区域对应哪个状态，然后告诉我。")


if __name__ == "__main__":
    main()
