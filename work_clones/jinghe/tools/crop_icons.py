"""裁剪合成图为 5 个独立 256x256 透明背景 PNG + 多尺寸 ICO。"""

from PIL import Image
import os

SRC = r"G:\60 AllProgram\02 program\0001ICO图\Gemini_Generated_Image_27le9x27le9x27le.png"
OUT_DIR = r"G:\60 AllProgram\02 program\0001ICO图\output"
ICO_DIR = r"G:\60 AllProgram\02 program\assets\icons"

# 坐标来自用户测量（左上 x,y → 右下 x,y），加 5px 边距防裁边
PAD = 5
CROP_BOXES = {
    "idle.png": (222 - PAD, 186 - PAD, 376 + PAD, 316 + PAD),
    "paused.png": (222 - PAD, 434 - PAD, 376 + PAD, 552 + PAD),
    "syncing.png": (1031 - PAD, 186 - PAD, 1185 + PAD, 315 + PAD),
    "error.png": (1032 - PAD, 434 - PAD, 1183 + PAD, 551 + PAD),
    "app.png": (481 - PAD, 195 - PAD, 928 + PAD, 568 + PAD),  # 稍宽坐标
}


def remove_white_bg(img, threshold=235):
    """将接近白色的像素变为透明。"""
    data = list(img.getdata())
    new_data = []
    for pixel in data:
        r, g, b, a = pixel
        if r > threshold and g > threshold and b > threshold:
            new_data.append((255, 255, 255, 0))
        else:
            new_data.append(pixel)
    img.putdata(new_data)
    return img


def make_square(img):
    """将非正方形图片居中放入正方形画布（透明填充）。"""
    w, h = img.size
    if w == h:
        return img
    size = max(w, h)
    square = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset_x = (size - w) // 2
    offset_y = (size - h) // 2
    square.paste(img, (offset_x, offset_y), img)
    return square


def save_ico(png_path, ico_path, sizes=(16, 32, 48, 256)):
    """PNG → 多尺寸 ICO。"""
    img = Image.open(png_path).convert("RGBA")
    icon_sizes = [(s, s) for s in sizes if s <= max(img.size)]
    img.save(ico_path, format="ICO", sizes=icon_sizes)


def main():
    if not os.path.exists(SRC):
        print(f"找不到: {SRC}")
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(ICO_DIR, exist_ok=True)
    img = Image.open(SRC).convert("RGBA")
    print(f"源图: {img.size[0]}x{img.size[1]}")

    for filename, box in CROP_BOXES.items():
        # 裁剪
        cropped = img.crop(box)
        # 去白底
        cropped = remove_white_bg(cropped)
        # 正方形化
        cropped = make_square(cropped)
        # 缩放到 256x256
        final = cropped.resize((256, 256), Image.Resampling.LANCZOS)
        # 保存 PNG
        png_path = os.path.join(OUT_DIR, filename)
        final.save(png_path, "PNG")
        print(f"✅ PNG: {filename} ({box})")
        # 转 ICO
        ico_name = filename.replace(".png", ".ico")
        ico_path = os.path.join(ICO_DIR, ico_name)
        save_ico(png_path, ico_path)
        print(f"   ICO: {ico_name} → {ico_path}")

    print(f"\n完成！PNG 在: {OUT_DIR}")
    print(f"ICO 已覆盖到: {ICO_DIR}")


if __name__ == "__main__":
    main()
