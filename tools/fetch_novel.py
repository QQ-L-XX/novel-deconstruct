#!/usr/bin/env python3
"""
番茄小说章节批量抓取器
用法: python fetch_novel.py <novel_page_url> [output_dir] [--chapters N]

从番茄小说抓取免费章节（前10章全文）+ 完整章节目录。
如果有字体混淆，自动调用 decode_font.py 解码。
"""
import sys, os, json, re, time, requests
from io import BytesIO


def extract_json_from_html(html: str) -> dict | None:
    """从HTML中提取 __INITIAL_STATE__ JSON"""
    idx = html.find('__INITIAL_STATE__=')
    if idx < 0:
        return None
    json_start = html.find('{', idx)
    depth = 0
    for i in range(json_start, len(html)):
        if html[i] == '{': depth += 1
        elif html[i] == '}':
            depth -= 1
            if depth == 0:
                json_end = i + 1
                break
    return json.loads(html[json_start:json_end])


def get_novel_metadata(page_url: str) -> dict:
    """从小说主页提取元数据和完整章节目录"""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    resp = requests.get(page_url, headers=headers, timeout=30)
    data = extract_json_from_html(resp.text)

    if not data:
        raise ValueError("Could not extract page data")

    page = data.get('page', {})

    # Extract chapter list
    chapter_list_vol = page.get('chapterListWithVolume', [])
    all_chapters = []
    for vol in chapter_list_vol:
        for ch in vol:
            all_chapters.append({
                'num': int(ch.get('realChapterOrder', 0)),
                'title': ch.get('title', ''),
                'itemId': ch.get('itemId', ''),
                'volume': ch.get('volume_name', ''),
            })

    all_chapters.sort(key=lambda x: x['num'])

    return {
        'book_id': page.get('bookId', ''),
        'book_name': page.get('bookName', ''),
        'author': page.get('author', ''),
        'description': page.get('description', ''),
        'category': page.get('category', ''),
        'word_number': page.get('wordNumber', ''),
        'total_chapters': len(all_chapters),
        'status': page.get('creationStatus', ''),
        'chapters': all_chapters,
    }


def fetch_chapter_content(item_id: str, headers: dict) -> dict:
    """获取单章正文"""
    url = f"https://fanqienovel.com/reader/{item_id}"
    resp = requests.get(url, headers=headers, timeout=30)
    data = extract_json_from_html(resp.text)

    if not data:
        return {'error': 'No page data'}

    chapter_data = data.get('reader', {}).get('chapterData', {})
    content = chapter_data.get('content', '')
    title = chapter_data.get('title', '')
    word_count = chapter_data.get('chapterWordNumber', '0')

    return {
        'title': title,
        'word_count': word_count,
        'content': content,
        'content_length': len(re.sub(r'<[^>]+>', '', content)) if content else 0,
    }


def sample_chapters(total: int, free_count: int = 10) -> list[int]:
    """
    生成采样章节列表
    前free_count章全文 + 后续每(total/8)章取1章 + 最后10章
    """
    chapters = set(range(1, min(free_count + 1, total + 1)))

    step = max(1, total // 8)
    for n in range(free_count + 1, total - 9, step):
        chapters.add(n)

    for n in range(max(free_count + 1, total - 9), total + 1):
        chapters.add(n)

    return sorted(chapters)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Fetch novel chapters from fanqienovel.com')
    parser.add_argument('url', help='Novel page URL')
    parser.add_argument('-o', '--output', default=None, help='Output directory')
    parser.add_argument('-c', '--chapters', type=int, default=10, help='Free chapters available (default: 10)')
    parser.add_argument('--sample-only', action='store_true', help='Only download sampled chapters')
    parser.add_argument('--mapping', default=None, help='Path to font mapping JSON (from decode_font.py)')
    args = parser.parse_args()

    output_dir = args.output or os.path.join(os.getcwd(), 'novel_fetch_output')
    os.makedirs(output_dir, exist_ok=True)

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # Step 1: Get metadata
    print(f"Fetching metadata from {args.url}...")
    meta = get_novel_metadata(args.url)
    print(f"  Book: {meta['book_name']}")
    print(f"  Author: {meta['author']}")
    print(f"  Chapters: {meta['total_chapters']}")

    # Save metadata
    with open(os.path.join(output_dir, '_metadata.json'), 'w', encoding='utf-8') as f:
        json.dump({k: v for k, v in meta.items() if k != 'chapters'}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, '_chapter_index.json'), 'w', encoding='utf-8') as f:
        json.dump(meta['chapters'], f, ensure_ascii=False, indent=2)

    # Step 2: Load font mapping if provided
    mapping = {}
    if args.mapping and os.path.exists(args.mapping):
        with open(args.mapping, 'r', encoding='utf-8') as f:
            mapping = json.load(f)
        print(f"Loaded {len(mapping)} font mappings")

    # Step 3: Select chapters to fetch
    if args.sample_only or meta['total_chapters'] > 20:
        targets = sample_chapters(meta['total_chapters'], args.chapters)
        print(f"Sampling {len(targets)} chapters out of {meta['total_chapters']}")
    else:
        targets = list(range(1, meta['total_chapters'] + 1))

    # Step 4: Fetch chapters
    chapter_map = {ch['num']: ch for ch in meta['chapters']}
    total_processed = 0

    for ch_num in targets:
        ch = chapter_map.get(ch_num)
        if not ch:
            print(f"  Ch {ch_num}: not found in index, skipping")
            continue

        filename = f"第{ch_num:03d}章.txt"
        filepath = os.path.join(output_dir, filename)

        if os.path.exists(filepath):
            print(f"  [{total_processed+1}/{len(targets)}] Ch {ch_num}: already exists")
            total_processed += 1
            continue

        try:
            result = fetch_chapter_content(ch['itemId'], headers)

            if 'error' in result:
                print(f"  [{total_processed+1}/{len(targets)}] Ch {ch_num}: {result['error']}")
                continue

            text = result['content']
            if mapping:
                for pua_char, real_char in mapping.items():
                    text = text.replace(pua_char, real_char)

            # Clean HTML
            text = re.sub(r'<p>', '', text)
            text = re.sub(r'</p>', '\n', text)
            text = re.sub(r'<[^>]+>', '', text)
            text = re.sub(r'\n{3,}', '\n\n', text).strip()

            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"{result['title']}\n\n{text}")

            status = 'FULL' if result['content_length'] > 1000 else f"PREVIEW ({result['content_length']} chars)"
            print(f"  [{total_processed+1}/{len(targets)}] Ch {ch_num}: {status} -> {filename}")
            total_processed += 1

            time.sleep(1.5)  # Rate limiting

        except Exception as e:
            print(f"  [{total_processed+1}/{len(targets)}] Ch {ch_num}: ERROR - {e}")

    print(f"\nDone! {total_processed} chapters saved to: {output_dir}")


if __name__ == "__main__":
    main()
