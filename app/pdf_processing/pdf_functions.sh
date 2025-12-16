#!/bin/bash

# ==============================
# 設定
# ==============================

# Dropboxのローカルルートディレクトリ
DROPBOX_ROOT_LOCAL="/home/comlab/Dropbox/Apps/abstsystem"

# 監視対象のルートフォルダ (submit)
WATCH_ROOT_LOCAL_SUBMIT="${DROPBOX_ROOT_LOCAL}/submit"

# クロップ済みPDFの保存先ルートフォルダ (crop)
CROP_ROOT_LOCAL="${DROPBOX_ROOT_LOCAL}/crop"

# 処理対象のサブディレクトリ
TARGET_SUBDIRS=("abst" "full-text")

# pdfcropのマージン設定 (pt単位)
CROP_MARGIN="0" 

# ==============================
# ユーティリティ関数
# ==============================

# ログ出力関数 (ターミナルに出力)
output() {
    # タイムスタンプ付きで標準出力にecho
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $1"
}

# 必要なフォルダ構造を作成する関数
create_initial_folders() {
    output "📂 フォルダ構造の確認・作成を開始します。ルート: ${CROP_ROOT_LOCAL}"
    for sub_dir in "${TARGET_SUBDIRS[@]}"; do
        mkdir -p "${WATCH_ROOT_LOCAL_SUBMIT}/${sub_dir}"
        mkdir -p "${CROP_ROOT_LOCAL}/${sub_dir}"
    done
    output "✅ 基本フォルダの作成が完了しました。"
}

# PDFファイルを処理するメイン関数
process_pdf() {
    local src_path="$1"
    
    # 提出ルートからの相対パスを取得
    local relative_path=$(echo "$src_path" | sed "s|^${WATCH_ROOT_LOCAL_SUBMIT}/||")
    
    # パスからコンテンツタイプと学籍番号を抽出
    IFS='/' read -r content_type student_id filename <<< "$relative_path"
    
    # パス構造のチェック
    if [[ ! " ${TARGET_SUBDIRS[@]} " =~ " ${content_type} " ]]; then
        output "⚠️ パス構造が不正でスキップされました (タイプ不明): $src_path"
        return
    fi
    
    # 学籍番号の存在チェック
    if [ -z "$student_id" ]; then
        output "⚠️ 学籍番号が抽出できませんでした: $src_path"
        return
    fi

    # 保存先フォルダの決定と作成
    local dest_dir="${CROP_ROOT_LOCAL}/${content_type}/${student_id}"
    mkdir -p "$dest_dir"
    
    # 保存ファイル名 (student_id.pdf)
    local dest_filename="${student_id}.pdf"
    local dest_path="${dest_dir}/${dest_filename}"
    
    # 💡 競合回避のため、一時ファイルは監視対象外の /tmp ディレクトリに出力する
    local temp_path="/tmp/$(basename "$src_path" .pdf)-crop-$(uuidgen).pdf"
    
    output "⚙️ 処理開始: $filename (${student_id} / ${content_type})"
    
    # pdfcropの実行 (標準エラー出力を抑制するため 2>/dev/null を追加)
    if /usr/bin/pdfcrop --margins "$CROP_MARGIN" "$src_path" "$temp_path" 2>/dev/null; then
        
        # 成功した場合、一時ファイルを出力先に移動してリネーム
        mv "$temp_path" "$dest_path"
        output "💾 自動クロップ成功 (マージン ${CROP_MARGIN}pt): $filename -> $dest_path"
        
        # 処理完了後、元の提出ファイルを削除 (オプション: 必要に応じてコメントアウト)
        # rm "$src_path"
        # output "🗑️ 元ファイル削除: $src_path"

    else
        output "❌ PDF自動クロップ失敗: $filename"
        # 失敗した場合、/tmp内のファイルをクリーンアップ
        [ -f "$temp_path" ] && rm "$temp_path"
    fi
}