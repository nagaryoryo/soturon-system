#!/bin/bash

# ==============================
# 設定
# ==============================

# ログファイル
LOG_FILE="./pdf_cropper.log"

# Dropboxのローカルルートディレクトリ
# Pythonスクリプトに合わせる
DROPBOX_ROOT_LOCAL="/home/comlab/Dropbox/Apps/abstsystem"

# 監視対象のルートフォルダ (submit)
WATCH_ROOT_LOCAL_SUBMIT="${DROPBOX_ROOT_LOCAL}/submit"

# クロップ済みPDFの保存先ルートフォルダ (crop)
CROP_ROOT_LOCAL="${DROPBOX_ROOT_LOCAL}/crop"

# 処理対象のサブディレクトリ
TARGET_SUBDIRS=("abst" "full-text")

# pdfcropのマージン設定 (pt単位)
# 💡 0に設定することで、コンテンツの境界線ギリギリまで自動でトリミングします
CROP_MARGIN="0" 

# ==============================
# ユーティリティ関数
# ==============================

# ログ出力関数
log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $1" | tee -a "$LOG_FILE"
}

# 必要なフォルダ構造を作成する関数
create_initial_folders() {
    log "📂 フォルダ構造の確認・作成を開始します。ルート: ${CROP_ROOT_LOCAL}"
    for sub_dir in "${TARGET_SUBDIRS[@]}"; do
        # 監視元フォルダの存在確認 (提出元)
        mkdir -p "${WATCH_ROOT_LOCAL_SUBMIT}/${sub_dir}"
        # クロップ先フォルダの作成
        mkdir -p "${CROP_ROOT_LOCAL}/${sub_dir}"
    done
    log "✅ 基本フォルダの作成が完了しました。"
}

# PDFファイルを処理するメイン関数
process_pdf() {
    local src_path="$1"
    
    # 提出ルートからの相対パスを取得
    # 例: submit/abst/S230001/file.pdf -> abst/S230001/file.pdf
    local relative_path=$(echo "$src_path" | sed "s|^${WATCH_ROOT_LOCAL_SUBMIT}/||")
    
    # パスからコンテンツタイプと学籍番号を抽出
    # IFS (Internal Field Separator) を "/" に設定し、パスを分割
    IFS='/' read -r content_type student_id filename <<< "$relative_path"
    
    # パス構造のチェック
    if [[ ! " ${TARGET_SUBDIRS[@]} " =~ " ${content_type} " ]]; then
        log "⚠️ パス構造が不正でスキップされました (タイプ不明): $src_path"
        return
    fi
    
    # 学籍番号の存在チェック (ここでは単純に空でないか確認)
    if [ -z "$student_id" ]; then
        log "⚠️ 学籍番号が抽出できませんでした: $src_path"
        return
    fi

    # 保存先フォルダの決定と作成
    local dest_dir="${CROP_ROOT_LOCAL}/${content_type}/${student_id}"
    mkdir -p "$dest_dir"
    
    # 保存ファイル名 (student_id.pdf)
    local dest_filename="${student_id}.pdf"
    local dest_path="${dest_dir}/${dest_filename}"
    
    # 一時ファイル名 (pdfcropが内部で使用)
    # pdfcropは通常、一時ファイルに -crop を付加した名前を使用しますが、
    # 出力パスを明示的に指定するため、この変数は単に出力先を定義します。
    local temp_path="${src_path%.*}-crop.pdf" 
    
    log "⚙️ 処理開始: $filename (${student_id} / ${content_type})"
    
    # 既にクロップ済みのファイルが存在するかチェック
    if [ -f "$dest_path" ]; then
        log "ℹ️ クロップ済みファイルが既に存在します: $dest_path。スキップします。"
        return
    fi

    # pdfcropの実行
    # --margins "0" により、コンテンツ境界線まで自動クロップ
    if /usr/bin/pdfcrop --margins "$CROP_MARGIN" "$src_path" "$temp_path"; then
        
        # 成功した場合、一時ファイルを出力先に移動してリネーム
        mv "$temp_path" "$dest_path"
        log "💾 自動クロップ成功 (マージン ${CROP_MARGIN}pt): $filename -> $dest_path"
        
        # 処理完了後、元の提出ファイルを削除 (オプション: 必要に応じてコメントアウト)
        # rm "$src_path"
        # log "🗑️ 元ファイル削除: $src_path"

    else
        log "❌ PDF自動クロップ失敗: $filename"
        # 失敗した場合、pdfcropが作成した可能性のある一時ファイルをクリーンアップ
        [ -f "$temp_path" ] && rm "$temp_path"
    fi
}

# ==============================
# メイン実行ブロック
# ==============================

log "🚀 PDFクロップ処理を開始します。"

# 1. フォルダ構造の確認・作成
create_initial_folders

# 2. 監視対象ディレクトリ内の全PDFファイルを検索し、処理する
# find ... -type f -name "*.pdf" : submit以下の全てのPDFファイルを見つける
# while read -r src_path : 見つけたファイルを1行ずつ処理
find "$WATCH_ROOT_LOCAL_SUBMIT" -type f -name "*.pdf" | while read -r src_path; do
    process_pdf "$src_path"
done

log "✅ PDFクロップ処理を完了しました。"

exit 0