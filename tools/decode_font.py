#!/usr/bin/env python3
"""
番茄小说字体解码器
用法: python decode_font.py <font_url_or_html_file> [output_json_path]

从番茄小说的自定义字体中提取 PUA codepoint → 真实汉字的映射表。
使用 fontTools 解析字体 + ddddocr OCR 识别渲染后的字形。
"""
import sys, os, json, requests
from io import BytesIO
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
import ddddocr


def extract_font_url_from_html(html_path: str) -> str | None:
    """从番茄页面HTML中提取字体URL"""
    import re
    with open(html_path, 'r', encoding='utf-8') as f:
        html = f.read()
    match = re.search(r'url\((https://[^)]*\.woff2)\)', html)
    if match:
        return match.group(1)
    return None


def download_font(font_url: str) -> bytes:
    """下载字体文件"""
    resp = requests.get(font_url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }, timeout=30)
    resp.raise_for_status()
    return resp.content


def build_mapping(font_bytes: bytes, font_path: str = None) -> dict[str, str]:
    """
    构建 PUA字符 → 真实汉字 的映射表
    1. 保存字体为临时文件供PIL加载
    2. 用fontTools提取cmap（PUA codepoint → glyph ID）
    3. 用PIL渲染每个PUA字符 → ddddocr OCR识别
    """
    font = TTFont(BytesIO(font_bytes))
    cmap = font.getBestCmap()

    if not cmap:
        raise ValueError("Font has no usable cmap table")

    # Write font to temp file for PIL
    if not font_path:
        font_path = os.path.join(os.path.dirname(__file__), "_temp_font.woff2")
    with open(font_path, 'wb') as f:
        f.write(font_bytes)

    pil_font = ImageFont.truetype(font_path, 48)
    ocr = ddddocr.DdddOcr(show_ad=False)

    mapping = {}
    pua_codepoints = list(cmap.keys())
    total = len(pua_codepoints)

    for i, codepoint in enumerate(pua_codepoints):
        pua_char = chr(codepoint)

        # Render character
        img = Image.new('RGB', (64, 64), 'white')
        draw = ImageDraw.Draw(img)
        draw.text((8, 4), pua_char, font=pil_font, fill='black')

        # OCR
        img_bytes = BytesIO()
        img.save(img_bytes, format='PNG')
        result = ocr.classification(img_bytes.getvalue())

        if result:
            mapping[pua_char] = result

        if (i + 1) % 100 == 0:
            print(f"  OCR progress: {i+1}/{total}")

    print(f"  Mapping built: {len(mapping)}/{total} characters decoded")
    return mapping


def decode_text(text: str, mapping: dict[str, str]) -> str:
    """用映射表解码混淆文本"""
    decoded = text
    for pua_char, real_char in mapping.items():
        decoded = decoded.replace(pua_char, real_char)
    return decoded


def main():
    if len(sys.argv) < 2:
        print("Usage: python decode_font.py <font_url|html_file> [output_json]")
        print("  font_url:  https://lf6-awef.bytetos.com/obj/awesome-font/c/xxx.woff2")
        print("  html_file: path to fanqie novel page HTML (auto-extracts font URL)")
        sys.exit(1)

    source = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else "font_mapping.json"

    # Determine if source is URL or file
    if source.startswith("http"):
        font_url = source
        font_bytes = download_font(font_url)
    elif os.path.isfile(source):
        font_url = extract_font_url_from_html(source)
        if not font_url:
            print("Error: Could not extract font URL from HTML")
            sys.exit(1)
        print(f"Extracted font URL: {font_url}")
        font_bytes = download_font(font_url)
    else:
        print(f"Error: {source} is not a valid URL or file")
        sys.exit(1)

    print(f"Building mapping ({len(font_bytes)} bytes font)...")
    mapping = build_mapping(font_bytes)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)

    print(f"Mapping saved to: {output_path}")
    # Show sample
    items = list(mapping.items())[:5]
    print("Sample mappings:")
    for pua, real in items:
        print(f"  U+{ord(pua):04X} -> {real}")


if __name__ == "__main__":
    main()
