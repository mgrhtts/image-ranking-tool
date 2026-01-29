#!/usr/bin/env python3
"""
画像ランキングツール
2枚の画像を比較してEloレーティングでランキングを作成します。
"""

import http.server
import json
import random
import shutil
import threading
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path

# 設定
HOST = "localhost"
PORT = 8000
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
RANKING_FILE = "ranking.json"
K_FACTOR = 32  # Eloレーティングの変動係数
DEFAULT_RATING = 1500  # 初期レーティング
REMOVED_FOLDER = "removed"  # 除外画像の移動先

# MIMEタイプマッピング
MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

# スクリプトのディレクトリを基準にする
SCRIPT_DIR = Path(__file__).parent.resolve()

# 最後に除外した画像の情報を保持（元に戻す機能用）
# [(元のファイル名, removedフォルダ内のファイル名), ...]
last_excluded_images = []


def get_image_files():
    """画像ファイルの一覧を取得"""
    images = []
    for f in SCRIPT_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
            images.append(f.name)
    return sorted(images)


def get_unique_path(folder, filename):
    """重複しないファイルパスを取得（同名ファイルがあれば番号を付ける）"""
    dst_path = folder / filename
    if not dst_path.exists():
        return dst_path

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while dst_path.exists():
        dst_path = folder / f"{stem}_{counter}{suffix}"
        counter += 1
    return dst_path


def move_to_removed(image_name):
    """画像をremovedフォルダに移動し、(元の名前, 移動後の名前)を返す"""
    src_path = SCRIPT_DIR / image_name
    if not src_path.exists() or src_path.suffix.lower() not in IMAGE_EXTENSIONS:
        return None

    removed_folder = SCRIPT_DIR / REMOVED_FOLDER
    removed_folder.mkdir(exist_ok=True)

    dst_path = get_unique_path(removed_folder, image_name)
    shutil.move(str(src_path), str(dst_path))
    return (image_name, dst_path.name)


def get_ranking_list(images=None, rankings=None, include_stats=True):
    """ソート済みランキングリストを取得"""
    if images is None:
        images = get_image_files()
    if rankings is None:
        rankings = load_rankings()

    ranking_list = []
    for img in images:
        r = rankings.get(img, {})
        item = {
            "name": img,
            "rating": r.get("rating", DEFAULT_RATING),
        }
        if include_stats:
            item["wins"] = r.get("wins", 0)
            item["losses"] = r.get("losses", 0)
            item["matches"] = r.get("matches", 0)
        ranking_list.append(item)

    ranking_list.sort(key=lambda x: x["rating"], reverse=True)
    return ranking_list


def load_rankings():
    """ランキングデータを読み込み"""
    ranking_path = SCRIPT_DIR / RANKING_FILE
    if ranking_path.exists():
        with open(ranking_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_rankings(rankings):
    """ランキングデータを保存"""
    ranking_path = SCRIPT_DIR / RANKING_FILE
    with open(ranking_path, "w", encoding="utf-8") as f:
        json.dump(rankings, f, ensure_ascii=False, indent=2)


def calculate_elo(winner_rating, loser_rating):
    """Eloレーティングを計算"""
    expected_winner = 1 / (1 + 10 ** ((loser_rating - winner_rating) / 400))
    expected_loser = 1 / (1 + 10 ** ((winner_rating - loser_rating) / 400))

    new_winner_rating = winner_rating + K_FACTOR * (1 - expected_winner)
    new_loser_rating = loser_rating + K_FACTOR * (0 - expected_loser)

    return round(new_winner_rating), round(new_loser_rating)


def get_next_pair(images, rankings):
    """次に比較する画像ペアを選択（70%で比較回数少ない優先、30%で完全ランダム）"""
    if len(images) < 2:
        return None, None

    # 70%の確率で比較回数が少ない画像を優先
    if random.random() < 0.7:
        # 比較回数でソート
        image_matches = []
        for img in images:
            matches = rankings.get(img, {}).get("matches", 0)
            image_matches.append((img, matches))

        image_matches.sort(key=lambda x: x[1])

        # 比較回数が少ない画像から選択
        candidates = [img for img, _ in image_matches[:max(len(images)//2, 2)]]

        if len(candidates) < 2:
            candidates = images.copy()

        img1 = random.choice(candidates)
        remaining = [img for img in images if img != img1]
        img2 = random.choice(remaining)
    else:
        # 30%の確率で完全ランダム
        img1, img2 = random.sample(images, 2)

    return img1, img2


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>画像ランキングツール</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            min-height: 100vh;
            color: #fff;
        }
        .header {
            text-align: center;
            padding: 20px;
            background: rgba(0,0,0,0.3);
        }
        .header h1 {
            font-size: 1.5rem;
            margin-bottom: 10px;
        }
        .stats {
            display: flex;
            justify-content: center;
            gap: 30px;
            font-size: 0.9rem;
            color: #aaa;
        }
        .nav-buttons {
            display: flex;
            justify-content: center;
            gap: 10px;
            margin-top: 15px;
        }
        .nav-buttons button {
            padding: 8px 20px;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.9rem;
            transition: all 0.2s;
        }
        .btn-compare {
            background: #4CAF50;
            color: white;
        }
        .btn-ranking {
            background: #2196F3;
            color: white;
        }
        .nav-buttons button:hover {
            transform: scale(1.05);
            filter: brightness(1.1);
        }
        .nav-buttons button.active {
            box-shadow: 0 0 10px currentColor;
        }

        /* 比較画面 */
        .compare-container {
            display: flex;
            justify-content: center;
            align-items: stretch;
            gap: 20px;
            padding: 20px;
            max-width: 1400px;
            margin: 0 auto;
        }
        .image-card {
            flex: 1;
            max-width: 45%;
            background: rgba(255,255,255,0.1);
            border-radius: 15px;
            padding: 15px;
            cursor: pointer;
            transition: all 0.3s;
            display: flex;
            flex-direction: column;
        }
        .image-card:hover {
            transform: scale(1.02);
            background: rgba(255,255,255,0.15);
            box-shadow: 0 10px 40px rgba(0,0,0,0.3);
        }
        .image-card img {
            width: 100%;
            height: auto;
            max-height: 70vh;
            object-fit: contain;
            border-radius: 10px;
        }
        .image-info {
            margin-top: 10px;
            text-align: center;
            font-size: 0.85rem;
            color: #ccc;
            word-break: break-all;
        }
        .image-rating {
            color: #ffd700;
            font-weight: bold;
        }
        .or-text {
            display: flex;
            align-items: center;
            font-size: 1.5rem;
            color: #666;
            font-weight: bold;
        }
        .skip-btn {
            display: block;
            margin: 20px auto;
            padding: 10px 30px;
            background: rgba(255,255,255,0.1);
            border: 1px solid rgba(255,255,255,0.3);
            color: #aaa;
            border-radius: 5px;
            cursor: pointer;
            transition: all 0.2s;
        }
        .skip-btn:hover {
            background: rgba(255,255,255,0.2);
            color: #fff;
        }

        /* ランキング画面 */
        .ranking-container {
            max-width: 1000px;
            margin: 0 auto;
            padding: 20px;
            display: none;
        }
        .ranking-list {
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .ranking-item {
            display: flex;
            align-items: center;
            background: rgba(255,255,255,0.1);
            border-radius: 10px;
            padding: 10px 15px;
            gap: 15px;
        }
        .ranking-item:hover {
            background: rgba(255,255,255,0.15);
        }
        .rank-number {
            font-size: 1.5rem;
            font-weight: bold;
            min-width: 50px;
            text-align: center;
        }
        .rank-1 { color: #ffd700; }
        .rank-2 { color: #c0c0c0; }
        .rank-3 { color: #cd7f32; }
        .ranking-item img {
            width: 80px;
            height: 80px;
            object-fit: cover;
            border-radius: 8px;
            cursor: pointer;
            transition: transform 0.2s;
        }
        .ranking-item img:hover {
            transform: scale(1.1);
        }

        /* モーダル */
        .modal {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.9);
            z-index: 1000;
            justify-content: center;
            align-items: center;
            cursor: pointer;
        }
        .modal.active {
            display: flex;
        }
        .modal-content {
            max-width: 90%;
            max-height: 90%;
            object-fit: contain;
            border-radius: 10px;
            box-shadow: 0 0 30px rgba(0, 0, 0, 0.5);
        }
        .modal-close {
            position: absolute;
            top: 20px;
            right: 30px;
            font-size: 40px;
            color: #fff;
            cursor: pointer;
            transition: color 0.2s;
        }
        .modal-close:hover {
            color: #ff6b6b;
        }
        .modal-filename {
            position: absolute;
            bottom: 20px;
            left: 50%;
            transform: translateX(-50%);
            color: #fff;
            font-size: 1rem;
            background: rgba(0, 0, 0, 0.7);
            padding: 10px 20px;
            border-radius: 5px;
            max-width: 80%;
            text-align: center;
            word-break: break-all;
        }
        .ranking-info {
            flex: 1;
        }
        .ranking-name {
            font-size: 0.9rem;
            margin-bottom: 5px;
            word-break: break-all;
        }
        .ranking-stats {
            font-size: 0.8rem;
            color: #aaa;
        }
        .rating-value {
            color: #ffd700;
            font-weight: bold;
        }

        .no-images {
            text-align: center;
            padding: 50px;
            color: #aaa;
        }

        .message {
            text-align: center;
            padding: 20px;
            font-size: 1.1rem;
        }

        /* 削除ボタン */
        .btn-delete-below {
            padding: 6px 12px;
            background: #dc3545;
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.75rem;
            transition: all 0.2s;
            white-space: nowrap;
        }
        .btn-delete-below:hover {
            background: #c82333;
            transform: scale(1.05);
        }

        /* 確認ダイアログ */
        .confirm-dialog {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.8);
            z-index: 2000;
            justify-content: center;
            align-items: center;
        }
        .confirm-dialog.active {
            display: flex;
        }
        .confirm-content {
            background: #2a2a4a;
            padding: 30px;
            border-radius: 15px;
            max-width: 500px;
            text-align: center;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.5);
        }
        .confirm-content h3 {
            margin-bottom: 15px;
            color: #ff6b6b;
        }
        .confirm-content p {
            margin-bottom: 10px;
            color: #ccc;
        }
        .confirm-content .delete-count {
            font-size: 1.2rem;
            color: #ffd700;
            margin: 15px 0;
        }
        .confirm-buttons {
            display: flex;
            justify-content: center;
            gap: 15px;
            margin-top: 20px;
        }
        .confirm-buttons button {
            padding: 10px 25px;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 1rem;
            transition: all 0.2s;
        }
        .btn-confirm-delete {
            background: #dc3545;
            color: white;
        }
        .btn-confirm-delete:hover {
            background: #c82333;
        }
        .btn-confirm-cancel {
            background: #6c757d;
            color: white;
        }
        .btn-confirm-cancel:hover {
            background: #5a6268;
        }

        /* エクスポートボタン */
        .export-section {
            text-align: center;
            margin-top: 20px;
            padding-top: 20px;
            border-top: 1px solid rgba(255,255,255,0.1);
        }
        .btn-export {
            padding: 12px 30px;
            background: #17a2b8;
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 1rem;
            transition: all 0.2s;
        }
        .btn-export:hover {
            background: #138496;
            transform: scale(1.05);
        }
        .btn-export:disabled {
            background: #6c757d;
            cursor: not-allowed;
            transform: none;
        }
        .export-result {
            margin-top: 15px;
            padding: 10px;
            border-radius: 5px;
            display: none;
        }
        .export-result.success {
            display: block;
            background: rgba(40, 167, 69, 0.2);
            color: #28a745;
        }
        .export-result.error {
            display: block;
            background: rgba(220, 53, 69, 0.2);
            color: #dc3545;
        }

        /* 除外ボタン */
        .btn-exclude {
            margin-top: 10px;
            padding: 6px 15px;
            background: #fd7e14;
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.8rem;
            transition: all 0.2s;
        }
        .btn-exclude:hover {
            background: #e96b02;
            transform: scale(1.05);
        }

        /* 元に戻すボタン */
        .btn-undo {
            padding: 8px 20px;
            background: #6c757d;
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.9rem;
            transition: all 0.2s;
        }
        .btn-undo:hover {
            background: #5a6268;
            transform: scale(1.05);
        }
        .btn-undo:disabled {
            background: #3a3a3a;
            color: #666;
            cursor: not-allowed;
            transform: none;
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>画像ランキングツール</h1>
        <div class="stats">
            <span>画像数: <strong id="total-images">0</strong></span>
            <span>比較回数: <strong id="total-matches">0</strong></span>
        </div>
        <div class="nav-buttons">
            <button class="btn-compare active" onclick="showCompare()">比較する</button>
            <button class="btn-ranking" onclick="showRanking()">ランキング</button>
            <button class="btn-undo" id="btn-undo" onclick="undoExclude()" disabled>元に戻す</button>
        </div>
    </div>

    <div id="compare-view">
        <div class="compare-container" id="compare-container">
            <!-- 動的に生成 -->
        </div>
        <button class="skip-btn" onclick="loadPair()">スキップ (別のペアを表示)</button>
    </div>

    <div class="ranking-container" id="ranking-view">
        <div class="export-section" style="margin-top: 0; margin-bottom: 20px; padding-top: 0; border-top: none;">
            <button class="btn-export" id="btn-export" onclick="exportRanking()">ランキング結果をエクスポート</button>
            <div class="export-result" id="export-result"></div>
        </div>
        <div class="ranking-list" id="ranking-list">
            <!-- 動的に生成 -->
        </div>
    </div>

    <!-- 拡大表示モーダル -->
    <div class="modal" id="image-modal" onclick="closeModal()">
        <span class="modal-close">&times;</span>
        <img class="modal-content" id="modal-image" onclick="event.stopPropagation()">
        <div class="modal-filename" id="modal-filename"></div>
    </div>

    <!-- 除外確認ダイアログ -->
    <div class="confirm-dialog" id="confirm-dialog">
        <div class="confirm-content">
            <h3>画像除外の確認</h3>
            <p>以下の順位から画像を除外します:</p>
            <div class="delete-count">
                <span id="delete-rank"></span>位以下 (<span id="delete-count"></span>枚)
            </div>
            <p style="color: #fd7e14; font-size: 0.9rem;">画像はremovedフォルダに移動されます。</p>
            <div class="confirm-buttons">
                <button class="btn-confirm-cancel" onclick="closeConfirmDialog()">キャンセル</button>
                <button class="btn-confirm-delete" onclick="executeDelete()">除外する</button>
            </div>
        </div>
    </div>

    <script>
        let currentPair = [null, null];
        let currentRankings = [];
        let deleteFromRank = 0;

        function escapeHtml(str) {
            const div = document.createElement('div');
            div.textContent = str;
            return div.innerHTML;
        }

        async function fetchAPI(endpoint) {
            const res = await fetch('/api/' + endpoint);
            return res.json();
        }

        async function postAPI(endpoint, body) {
            const res = await fetch('/api/' + endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body)
            });
            return res.json();
        }

        async function loadPair() {
            const data = await fetchAPI('pair');
            currentPair = [data.image1, data.image2];

            document.getElementById('total-images').textContent = data.total_images;
            document.getElementById('total-matches').textContent = data.total_matches;

            const container = document.getElementById('compare-container');

            if (!data.image1 || !data.image2) {
                container.innerHTML = '<div class="no-images">比較する画像がありません。<br>このフォルダに画像ファイルを配置してください。</div>';
                return;
            }

            container.innerHTML = `
                <div style="display: flex; flex-direction: column; align-items: center; flex: 1; max-width: 45%;">
                    <div class="image-card" onclick="vote(0)" style="max-width: 100%;">
                        <img src="/images/${encodeURIComponent(data.image1)}" alt="">
                        <div class="image-info">
                            ${escapeHtml(data.image1)}<br>
                            <span class="image-rating">Rating: ${data.rating1}</span>
                        </div>
                    </div>
                    <button class="btn-exclude" onclick="excludeImage(0)">この画像を除外</button>
                </div>
                <div class="or-text">VS</div>
                <div style="display: flex; flex-direction: column; align-items: center; flex: 1; max-width: 45%;">
                    <div class="image-card" onclick="vote(1)" style="max-width: 100%;">
                        <img src="/images/${encodeURIComponent(data.image2)}" alt="">
                        <div class="image-info">
                            ${escapeHtml(data.image2)}<br>
                            <span class="image-rating">Rating: ${data.rating2}</span>
                        </div>
                    </div>
                    <button class="btn-exclude" onclick="excludeImage(1)">この画像を除外</button>
                </div>
            `;
        }

        async function vote(winnerIndex) {
            const winner = currentPair[winnerIndex];
            const loser = currentPair[1 - winnerIndex];

            await postAPI('vote', { winner, loser });
            loadPair();
        }

        async function loadRanking() {
            const data = await fetchAPI('ranking');
            const list = document.getElementById('ranking-list');

            document.getElementById('total-images').textContent = data.total_images;
            document.getElementById('total-matches').textContent = data.total_matches;

            if (data.rankings.length === 0) {
                list.innerHTML = '<div class="no-images">まだランキングがありません。<br>比較を開始してください。</div>';
                return;
            }

            currentRankings = data.rankings;
            list.innerHTML = data.rankings.map((item, index) => `
                <div class="ranking-item">
                    <div class="rank-number rank-${index + 1}">#${index + 1}</div>
                    <img src="/images/${encodeURIComponent(item.name)}" alt="" onclick="openModal(${index})">
                    <div class="ranking-info">
                        <div class="ranking-name">${escapeHtml(item.name)}</div>
                        <div class="ranking-stats">
                            <span class="rating-value">Rating: ${item.rating}</span> |
                            勝: ${item.wins} / 負: ${item.losses} / 比較: ${item.matches}回
                        </div>
                    </div>
                    <button class="btn-delete-below" onclick="confirmDeleteBelow(${index + 1})">この画像以下を除外</button>
                </div>
            `).join('');
        }

        function showCompare() {
            document.getElementById('compare-view').style.display = 'block';
            document.getElementById('ranking-view').style.display = 'none';
            document.querySelector('.btn-compare').classList.add('active');
            document.querySelector('.btn-ranking').classList.remove('active');
            loadPair();
        }

        function showRanking() {
            document.getElementById('compare-view').style.display = 'none';
            document.getElementById('ranking-view').style.display = 'block';
            document.querySelector('.btn-compare').classList.remove('active');
            document.querySelector('.btn-ranking').classList.add('active');
            loadRanking();
        }

        // モーダル関連
        function openModal(index) {
            event.stopPropagation();
            const filename = currentRankings[index].name;
            const modal = document.getElementById('image-modal');
            const modalImg = document.getElementById('modal-image');
            const modalFilename = document.getElementById('modal-filename');

            modalImg.src = '/images/' + encodeURIComponent(filename);
            modalFilename.textContent = filename;
            modal.classList.add('active');
            document.body.style.overflow = 'hidden';
        }

        function closeModal() {
            const modal = document.getElementById('image-modal');
            modal.classList.remove('active');
            document.body.style.overflow = '';
        }

        // ESCキーでモーダルを閉じる
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') {
                closeModal();
                closeConfirmDialog();
            }
        });

        // 削除確認ダイアログを表示
        function confirmDeleteBelow(rank) {
            deleteFromRank = rank;
            const deleteCount = currentRankings.length - rank + 1;
            document.getElementById('delete-rank').textContent = rank;
            document.getElementById('delete-count').textContent = deleteCount;
            document.getElementById('confirm-dialog').classList.add('active');
            document.body.style.overflow = 'hidden';
        }

        // 削除確認ダイアログを閉じる
        function closeConfirmDialog() {
            document.getElementById('confirm-dialog').classList.remove('active');
            document.body.style.overflow = '';
        }

        // 除外を実行
        async function executeDelete() {
            const imagesToDelete = currentRankings.slice(deleteFromRank - 1).map(item => item.name);

            try {
                const result = await postAPI('delete-images', { images: imagesToDelete });
                if (result.success) {
                    closeConfirmDialog();
                    updateUndoButton();
                    loadRanking();
                } else {
                    alert('除外中にエラーが発生しました: ' + (result.error || '不明なエラー'));
                }
            } catch (error) {
                alert('除外中にエラーが発生しました: ' + error.message);
            }
        }

        // 画像を除外（removedフォルダに移動）
        async function excludeImage(index) {
            const filename = currentPair[index];
            if (!filename || !confirm(`「${filename}」を除外しますか？\n（removedフォルダに移動されます）`)) {
                return;
            }

            try {
                const result = await postAPI('exclude-image', { image: filename });
                if (result.success) {
                    updateUndoButton();
                    loadPair();
                } else {
                    alert('除外中にエラーが発生しました: ' + (result.error || '不明なエラー'));
                }
            } catch (error) {
                alert('除外中にエラーが発生しました: ' + error.message);
            }
        }

        // ランキング結果をエクスポート
        async function exportRanking() {
            if (currentRankings.length === 0) {
                alert('エクスポートするランキングがありません。');
                return;
            }

            const btn = document.getElementById('btn-export');
            const resultDiv = document.getElementById('export-result');

            btn.disabled = true;
            btn.textContent = 'エクスポート中...';
            resultDiv.className = 'export-result';
            resultDiv.style.display = 'none';

            try {
                const result = await postAPI('export-ranking', {});
                if (result.success) {
                    resultDiv.className = 'export-result success';
                    resultDiv.innerHTML = `エクスポート完了！<br>フォルダ: ${result.folder}<br>ファイル数: ${result.count}枚`;
                } else {
                    resultDiv.className = 'export-result error';
                    resultDiv.textContent = 'エラー: ' + (result.error || '不明なエラー');
                }
            } catch (error) {
                resultDiv.className = 'export-result error';
                resultDiv.textContent = 'エラー: ' + error.message;
            } finally {
                btn.disabled = false;
                btn.textContent = 'ランキング結果をエクスポート';
            }
        }

        // 元に戻すボタンの状態を更新
        async function updateUndoButton() {
            try {
                const result = await fetchAPI('undo-status');
                const btn = document.getElementById('btn-undo');
                if (result.canUndo) {
                    btn.disabled = false;
                    btn.textContent = `元に戻す (${result.count}枚)`;
                } else {
                    btn.disabled = true;
                    btn.textContent = '元に戻す';
                }
            } catch (error) {
                console.error('Failed to update undo button:', error);
            }
        }

        // 最後に除外した画像を元に戻す
        async function undoExclude() {
            try {
                const result = await postAPI('undo-exclude', {});
                if (result.success) {
                    updateUndoButton();
                    // 現在の画面に応じて再読み込み
                    if (document.getElementById('compare-view').style.display !== 'none') {
                        loadPair();
                    } else {
                        loadRanking();
                    }
                } else {
                    alert('元に戻す操作に失敗しました: ' + (result.error || '不明なエラー'));
                }
            } catch (error) {
                alert('元に戻す操作に失敗しました: ' + error.message);
            }
        }

        // 初期化
        loadPair();
        updateUndoButton();
    </script>
</body>
</html>
"""


class ImageRankerHandler(http.server.BaseHTTPRequestHandler):
    """HTTPリクエストハンドラー"""

    def log_message(self, format, *args):
        """ログを簡略化"""
        pass

    def send_json(self, data, status=200):
        """JSONレスポンスを送信"""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def send_html(self, html):
        """HTMLレスポンスを送信"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def read_json_body(self):
        """リクエストボディをJSONとして読み取り"""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        return json.loads(body)

    def do_GET(self):
        """GETリクエスト処理"""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "":
            self.send_html(HTML_TEMPLATE)

        elif path.startswith("/images/"):
            # 画像ファイルを配信
            filename = urllib.parse.unquote(path[8:])
            filepath = SCRIPT_DIR / filename

            if filepath.exists() and filepath.suffix.lower() in IMAGE_EXTENSIONS:
                mime = MIME_TYPES.get(filepath.suffix.lower(), "application/octet-stream")
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.end_headers()
                with open(filepath, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_response(404)
                self.end_headers()

        elif path == "/api/pair":
            # 次の比較ペアを取得
            images = get_image_files()
            rankings = load_rankings()

            img1, img2 = get_next_pair(images, rankings)

            total_matches = sum(r.get("matches", 0) for r in rankings.values()) // 2

            data = {
                "image1": img1,
                "image2": img2,
                "rating1": rankings.get(img1, {}).get("rating", 1500) if img1 else 0,
                "rating2": rankings.get(img2, {}).get("rating", 1500) if img2 else 0,
                "total_images": len(images),
                "total_matches": total_matches,
            }
            self.send_json(data)

        elif path == "/api/ranking":
            # ランキング一覧を取得
            images = get_image_files()
            rankings = load_rankings()
            ranking_list = get_ranking_list(images, rankings, include_stats=True)
            total_matches = sum(r.get("matches", 0) for r in rankings.values()) // 2

            self.send_json({
                "rankings": ranking_list,
                "total_images": len(images),
                "total_matches": total_matches,
            })

        elif path == "/api/undo-status":
            # 元に戻す機能の状態を取得
            self.send_json({
                "canUndo": len(last_excluded_images) > 0,
                "count": len(last_excluded_images)
            })

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        """POSTリクエスト処理"""
        global last_excluded_images
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/vote":
            # 投票を処理
            data = self.read_json_body()
            winner = data.get("winner")
            loser = data.get("loser")

            if not winner or not loser:
                self.send_json({"error": "Invalid request"}, 400)
                return

            rankings = load_rankings()

            # 初期化
            default_entry = {"rating": DEFAULT_RATING, "wins": 0, "losses": 0, "matches": 0}
            if winner not in rankings:
                rankings[winner] = default_entry.copy()
            if loser not in rankings:
                rankings[loser] = default_entry.copy()

            # Eloレーティング計算
            new_winner_rating, new_loser_rating = calculate_elo(
                rankings[winner]["rating"],
                rankings[loser]["rating"]
            )

            # 更新
            rankings[winner]["rating"] = new_winner_rating
            rankings[winner]["wins"] += 1
            rankings[winner]["matches"] += 1

            rankings[loser]["rating"] = new_loser_rating
            rankings[loser]["losses"] += 1
            rankings[loser]["matches"] += 1

            save_rankings(rankings)

            self.send_json({"success": True})

        elif path == "/api/delete-images":
            # 画像を除外（removedフォルダに移動）
            data = self.read_json_body()
            images_to_delete = data.get("images", [])

            if not images_to_delete:
                self.send_json({"error": "No images specified"}, 400)
                return

            rankings = load_rankings()
            moved_count = 0
            errors = []
            excluded_list = []

            for img_name in images_to_delete:
                try:
                    result = move_to_removed(img_name)
                    if result:
                        moved_count += 1
                        excluded_list.append(result)
                        if img_name in rankings:
                            del rankings[img_name]
                except Exception as e:
                    errors.append(f"{img_name}: {str(e)}")

            save_rankings(rankings)
            last_excluded_images = excluded_list

            response = {"success": True, "deleted": moved_count}
            if errors:
                response["errors"] = errors
            self.send_json(response)

        elif path == "/api/exclude-image":
            # 画像を除外（removedフォルダに移動）
            data = self.read_json_body()
            image_name = data.get("image")

            if not image_name:
                self.send_json({"error": "No image specified"}, 400)
                return

            try:
                result = move_to_removed(image_name)
                if not result:
                    self.send_json({"error": "Image not found"}, 404)
                    return

                # ランキングからも削除
                rankings = load_rankings()
                if image_name in rankings:
                    del rankings[image_name]
                save_rankings(rankings)

                last_excluded_images = [result]
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)

        elif path == "/api/undo-exclude":
            # 最後に除外した画像を元に戻す
            if not last_excluded_images:
                self.send_json({"error": "元に戻す画像がありません"}, 400)
                return

            removed_folder = SCRIPT_DIR / REMOVED_FOLDER
            restored_count = 0
            errors = []

            for original_name, removed_name in last_excluded_images:
                src_path = removed_folder / removed_name
                dst_path = SCRIPT_DIR / original_name

                try:
                    if src_path.exists():
                        if dst_path.exists():
                            errors.append(f"{original_name}: 同名のファイルが既に存在します")
                            continue
                        shutil.move(str(src_path), str(dst_path))
                        restored_count += 1
                except Exception as e:
                    errors.append(f"{original_name}: {str(e)}")

            last_excluded_images = []

            response = {"success": True, "restored": restored_count}
            if errors:
                response["errors"] = errors
            self.send_json(response)

        elif path == "/api/export-ranking":
            # ランキング結果をエクスポート
            ranking_list = get_ranking_list(include_stats=False)

            if not ranking_list:
                self.send_json({"error": "エクスポートする画像がありません"}, 400)
                return

            # サブフォルダを作成（日時付き）
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            export_folder = SCRIPT_DIR / f"ranking_export_{timestamp}"
            export_folder.mkdir(exist_ok=True)

            copied_count = 0
            errors = []

            for rank, item in enumerate(ranking_list, start=1):
                src_path = SCRIPT_DIR / item["name"]
                new_filename = f"{rank:04d}_{item['name']}"
                dst_path = export_folder / new_filename

                try:
                    if src_path.exists():
                        shutil.copy2(src_path, dst_path)
                        copied_count += 1
                except Exception as e:
                    errors.append(f"{item['name']}: {str(e)}")

            response = {"success": True, "folder": export_folder.name, "count": copied_count}
            if errors:
                response["errors"] = errors
            self.send_json(response)

        else:
            self.send_response(404)
            self.end_headers()


def main():
    """メイン関数"""
    images = get_image_files()
    print(f"画像ランキングツール")
    print(f"=" * 40)
    print(f"検出された画像: {len(images)}枚")
    print(f"サーバー起動中: http://{HOST}:{PORT}")
    print(f"")
    print(f"終了するには Enter キーを押してください")
    print(f"=" * 40)

    # サーバーを別スレッドで起動
    server = http.server.HTTPServer((HOST, PORT), ImageRankerHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    # ブラウザを自動で開く
    webbrowser.open(f"http://{HOST}:{PORT}")

    # Enterキーで終了
    input()
    print("サーバーを終了します...")
    server.shutdown()


if __name__ == "__main__":
    main()
