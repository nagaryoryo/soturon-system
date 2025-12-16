#!/bin/bash

# エラーが発生した場合、スクリプトを即座に終了させる
set -e

# --- 変数定義 ---
# コンパイル対象の.texファイルがあるベースディレクトリ (入力)
SOURCE_BASE_DIR="/home/comlab/soturon-system/output/tex"
# PDFファイルの最終的な保存先ベースディレクトリ (出力 - Dropbox)
DEST_BASE_DIR="/home/comlab/Dropbox/Apps/abstsystem/abust-books"
# 研究室名のリストがあるCSVファイルのパス
LAB_NAME_CSV="/home/comlab/soturon-system/data_sheets/raw/lab_name.csv"

# 実行するコンパイルコマンド
COMMAND="cluttex -e uplatex"
echo "--- LaTeXコンパイル＆PDFファイル移動処理を開始 ---"

echo "---"

# ----------------------------------------------------
# 関数: コンパイルと移動処理を共通化
# ----------------------------------------------------
# usage: compile_and_move <source_dir> <file_name_without_ext> <dest_dir> <dest_pdf_name>
compile_and_move() {
    local SOURCE_DIR="$1"
    local FILE_NAME="$2"
    local DEST_DIR="$3"
    local DEST_PDF_NAME="$4"

    local SOURCE_TEX="${SOURCE_DIR}/${FILE_NAME}.tex"
    
    # ★★★ デバッグログ追加: TeXファイルが存在するかどうかをチェック ★★★
    echo "--- [DEBUG START] Processing: ${SOURCE_TEX} ---"
    # lsの実行結果により、ファイルが存在しない場合はエラーメッセージが出力される
    ls -l "${SOURCE_TEX}"
    echo "------------------------------------------"
    # ★★★ デバッグログ追加ここまで ★★★

    # .texファイルが存在するかチェック (研究室別でファイルがない場合があるため)
    if [ ! -f "${SOURCE_TEX}" ]; then
        echo "⚠️ WARNING: TeXファイルが見つかりません: ${SOURCE_TEX}。スキップします。"
        return 0
    fi
    
    # cluttexはコンパイルに成功すると、通常、この場所にPDFをコピーする
    local SOURCE_PDF_COPIED="${SOURCE_DIR}/${FILE_NAME}.pdf"

    echo "  > コンパイル: ${FILE_NAME}.tex (${SOURCE_DIR})"
    
    # PDFが出力される場所 (cluttexのコピー先) に移動してから実行
    (
        # ディレクトリが存在しない場合はエラー (set -e により停止)
        cd "${SOURCE_DIR}"
        # .texファイル名はカレントディレクトリからの相対パスで指定
        ${COMMAND} "${FILE_NAME}.tex"
    )

    # 出力先ディレクトリの作成
    mkdir -p "${DEST_DIR}"

    # 移動
    if [ -f "${SOURCE_PDF_COPIED}" ]; then
        echo "  > 移動先: ${DEST_DIR}/${DEST_PDF_NAME}"
        mv "${SOURCE_PDF_COPIED}" "${DEST_DIR}/${DEST_PDF_NAME}"
    else
        echo "🚨 ERROR: PDFファイルが見つかりません: ${SOURCE_PDF_COPIED}"
        return 1
    fi
}

echo "---"

# ----------------------------------------------------
# 1. 全体論文 (all) のコンパイルと移動
# ----------------------------------------------------
echo ""
echo "--- 1. 全体 (all) のテンプレートをコンパイル＆移動 ---"

# リンクなし版とリンク付き版の両方を処理
ALL_FILES=(
    "all_abst_template"
    "all_full-text_template"
    "p_link_all_abst_template" # リンク付き
    "p_link_all_full-text_template" # リンク付き
)
# PDFの保存先のサブディレクトリ
ALL_DESTS=(
    "all/abst"
    "all/full-text"
    "all/abst"
    "all/full-text"
)
# 最終的なPDFファイル名 (FILE_NAMEがp_link_を含む場合、DEST_PDF_NAMEもp_link_を含む)
ALL_PDF_NAMES=(
    "all_abst_template.pdf"
    "all_full-text_template.pdf"
    "p_link_all_abst_template.pdf"
    "p_link_all_full-text_template.pdf"
)

for i in "${!ALL_FILES[@]}"; do
    FILE_NAME="${ALL_FILES[$i]}"
    DEST_SUB_DIR="${ALL_DESTS[$i]}"
    DEST_PDF_NAME="${ALL_PDF_NAMES[$i]}" # 適切なPDF名を使用

    SOURCE_DIR="${SOURCE_BASE_DIR}/all"
    DEST_DIR="${DEST_BASE_DIR}/${DEST_SUB_DIR}"

    compile_and_move "${SOURCE_DIR}" "${FILE_NAME}" "${DEST_DIR}" "${DEST_PDF_NAME}"
done

echo "---"

# ----------------------------------------------------
# 2. 研究室 (labs) のコンパイルと移動
# ----------------------------------------------------
echo ""
echo "--- 2. 研究室ごとのテンプレートをコンパイル＆移動 ---"
echo "★★★★★★ CSVファイル読み込みデバッグ開始 ★★★★★★"

# LAB_NAME_CSVから研究室名を読み込む
while IFS= read -r lab_raw; do
    # ★★★ DEBUG: CSVから読み込んだ生の行を表示 ★★★
    echo "DEBUG CSV RAW: [${lab_raw}]" 
    
    # 1. CR (\r) を完全に削除 (CRLF対策を強化)
    # 2. その後、先頭/末尾の空白、タブ、全角スペース、ゼロ幅スペースなどを削除
    lab_temp=$(echo "$lab_raw" | tr -d '\r') # CRLF対策
    lab=$(echo "$lab_temp" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | tr -d '[:cntrl:]\t' | sed 's/　//g')

    if [ -z "$lab" ] || [[ "$lab" =~ ^# ]]; then
        echo "DEBUG SKIP: クリーンアップ後の文字列が空かコメントのためスキップ: [${lab}]"
        continue
    fi
    
    # ★★★ 最終解決策：問題の研究室名を強制的に正規化する ★★★
    # 読み込んだ文字列が「システムモデリング」またはそれに類似する場合、
    # 確実に動作する文字列に上書きする。
    if [[ "$lab" =~ "システムモデリング" ]]; then
        lab="システムモデリング"
        echo "★★ FORCE FIX: システムモデリングに強制正規化しました ★★"
    fi
    
    # デバッグ用出力: 読み込まれた（クリーンアップ後）の文字列を[ ]で囲んで確認
    echo "Processing Lab: [${lab}]" 
    
    # 厳密なクリーンアップを施した ${lab} を使用してパスを構築
    SOURCE_DIR="${SOURCE_BASE_DIR}/labs/${lab}"
    
    # TeXファイルが存在するかどうかの事前チェック (ディレクトリチェック)
    if [ ! -d "${SOURCE_DIR}" ]; then
        echo "⚠️ WARNING: 研究室ディレクトリが見つかりません: ${SOURCE_DIR}。スキップします。"
        continue
    fi

    # --- リンクなし: 要旨 (Abstruct) の処理 ---
    FILE_NAME_ABST="lab_abst_template"
    DEST_DIR_ABST="${DEST_BASE_DIR}/lab-group/abst/${lab}"
    DEST_PDF_ABST="${FILE_NAME_ABST}.pdf"
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_ABST}" "${DEST_DIR_ABST}" "${DEST_PDF_ABST}"

    # --- リンクなし: 全文 (Full-Text) の処理 ---
    FILE_NAME_FULL="lab_full-text_template"
    DEST_DIR_FULL="${DEST_BASE_DIR}/lab-group/full-text/${lab}"
    DEST_PDF_FULL="${FILE_NAME_FULL}.pdf"
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_FULL}" "${DEST_DIR_FULL}" "${DEST_PDF_FULL}"

    # --- リンク付き: 要旨 (Abstruct) の処理 ---
    FILE_NAME_ABST_LINK="p_link_lab_abst_template"
    DEST_PDF_ABST_LINK="${FILE_NAME_ABST_LINK}.pdf"
    # 保存先ディレクトリはリンクなしと同じ
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_ABST_LINK}" "${DEST_DIR_ABST}" "${DEST_PDF_ABST_LINK}"

    # --- リンク付き: 全文 (Full-Text) の処理 ---
    FILE_NAME_FULL_LINK="p_link_lab_full-text_template"
    DEST_PDF_FULL_LINK="${FILE_NAME_FULL_LINK}.pdf"
    # 保存先ディレクトリはリンクなしと同じ
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_FULL_LINK}" "${DEST_DIR_FULL}" "${DEST_PDF_FULL_LINK}"
done < "$LAB_NAME_CSV"

echo "★★★★★★ CSVファイル読み込みデバッグ終了 ★★★★★★"
echo "---"

# ----------------------------------------------------
# 3. セッション (session) のコンパイルと移動
# ----------------------------------------------------
echo ""
echo "--- 3. セッションごとのテンプレートをコンパイル＆移動 ---"

SESSION_PATTERNS=(
    "S1_R4101" "S1_R4102" "S1_R4103" "S2_R4101" "S2_R4102" "S2_R4103"
    "S3_R4101" "S3_R4102" "S3_R4103" "S4_R4101" "S4_R4102" "S4_R4103"
    "S5_R4101" "S5_R4102" "S5_R4103" "S6_R4101" "S6_R4102" "S6_R4103"
    "S7_R4101" "S7_R4102" "S7_R4103" "S8_R4101" "S8_R4102" "S8_R4103"
)

for session_room in "${SESSION_PATTERNS[@]}"; do
    ROOM_NUM=$(echo "${session_room}" | sed 's/.*R\([0-9]*\).*/\1/')
    SESSION_NUM=$(echo "${session_room}" | sed 's/S\([0-9]*\)_R.*/\1/')
    DEST_FOLDER="${ROOM_NUM}-S${SESSION_NUM}"

    SOURCE_DIR="${SOURCE_BASE_DIR}/session/${session_room}"
    
    # --- リンクなし: 要旨 (Abstruct) の処理 ---
    FILE_NAME_ABST="session_abst_template"
    DEST_DIR_ABST="${DEST_BASE_DIR}/session-group/abst/${DEST_FOLDER}"
    DEST_PDF_ABST="session_abst.pdf" # ファイル名を統一
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_ABST}" "${DEST_DIR_ABST}" "${DEST_PDF_ABST}"

    # --- リンクなし: 全文 (Full-Text) の処理 ---
    FILE_NAME_FULL="session_full-text_template"
    DEST_DIR_FULL="${DEST_BASE_DIR}/session-group/full-text/${DEST_FOLDER}"
    DEST_PDF_FULL="session_full-text.pdf" # ファイル名を統一
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_FULL}" "${DEST_DIR_FULL}" "${DEST_PDF_FULL}"
    
    # --- リンク付き: 要旨 (Abstruct) の処理 ---
    FILE_NAME_ABST_LINK="p_link_session_abst_template"
    DEST_PDF_ABST_LINK="p_link_session_abst.pdf" # ファイル名を統一
    # 保存先ディレクトリはリンクなしと同じ
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_ABST_LINK}" "${DEST_DIR_ABST}" "${DEST_PDF_ABST_LINK}"

    # --- リンク付き: 全文 (Full-Text) の処理 ---
    FILE_NAME_FULL_LINK="p_link_session_full-text_template"
    DEST_PDF_FULL_LINK="p_link_session_full-text.pdf" # ファイル名を統一
    # 保存先ディレクトリはリンクなしと同じ
    compile_and_move "${SOURCE_DIR}" "${FILE_NAME_FULL_LINK}" "${DEST_DIR_FULL}" "${DEST_PDF_FULL_LINK}"
done

echo ""
echo "--- すべてのLaTeXコンパイル（リンク付き・リンクなし両方）とPDF移動が正常に完了しました ---"