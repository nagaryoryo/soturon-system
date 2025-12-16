#!/bin/bash

# ==============================
# 設定と関数の読み込み
# ==============================

# 処理に必要な設定と関数を定義したファイルを読み込む
. "./pdf_functions.sh"

# sourceが失敗した場合、即座に終了する
if [ $? -ne 0 ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') [FATAL] ❌ ERROR: pdf_functions.sh の読み込みに失敗しました。" >&2
    exit 1
fi

# 監視対象のルートフォルダ (設定ファイルから引き継ぐ)
WATCH_DIR="${WATCH_ROOT_LOCAL_SUBMIT}"

# ==============================
# メイン実行ブロック (常時監視)
# ==============================

echo "$(date '+%Y-%m-%d %H:%M:%S') [LAUNCH] 🚀 PDF常時監視処理を開始します。監視ディレクトリ: ${WATCH_DIR}"

# inotify-toolsの存在チェック
if ! command -v inotifywait &> /dev/null
then
    echo "$(date '+%Y-%m-%d %H:%M:%S') [FATAL] ❌ ERROR: 'inotifywait' コマンドが見つかりません。インストールしてください。" >&2
    exit 1
fi

# 監視対象フォルダの存在チェック
if [ ! -d "$WATCH_DIR" ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') [FATAL] ❌ ERROR: 監視対象ディレクトリ ${WATCH_DIR} が存在しません。" >&2
    exit 1
fi

# 最初にフォルダ構造を一度作成しておく (ターミナルに結果を出力)
create_initial_folders

echo "$(date '+%Y-%m-%d %H:%M:%S') [WATCH] 💡 監視を開始しました。新しいPDFファイルの作成を待ち受けています。Ctrl+Cで停止します。"

# inotifywaitのメインループ
# -q: Quietモード (inotifywait自身の出力を抑制)
# -r, -m, -e: 監視設定
inotifywait -q -r -m -e close_write,moved_to --format '%w%f' "$WATCH_DIR" |
while read path_to_file; do
    
    # ファイルがPDFであるか、また存在するか確認
    if [[ "$path_to_file" =~ \.pdf$ ]] && [ -f "$path_to_file" ]; then
        
        echo "$(date '+%Y-%m-%d %H:%M:%S') [EVENT] 📁 PDFファイル作成イベントを検出: $path_to_file"
        
        # ファイルが完全に同期されるのを確実に待つために少し待機
        sleep 1
        
        # process_pdf関数を呼び出してクロップ処理を実行
        process_pdf "$path_to_file"
    fi
done

# この行は、Ctrl+Cで停止した場合などには通常実行されません。
echo "$(date '+%Y-%m-%d %H:%M:%S') [EXIT] 🛑 常時監視スクリプトが停止しました。"