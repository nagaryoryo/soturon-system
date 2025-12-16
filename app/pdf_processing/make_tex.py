import csv
import os
import configparser
from collections import defaultdict
import io
import re
import sys
import time
from typing import List, Dict, Set, Tuple, Any, Union

# --- 設定パラメータ ---
CONFIG_FILE_PATH = "/home/comlab/soturon-system/config/config.ini"
CSV_ENCODING = 'utf-8'
ACCESS_URL = "https://your-server/graduate-thesis-summary-2026" # 🚨 修正: URL内の年度を2026に変更

# INIファイルからパスを取得
config = configparser.ConfigParser()
try:
    config.read(CONFIG_FILE_PATH, encoding='utf-8')

    STUDENT_CSV_PATH = config['csv']['student'].replace('//', '/')
    LAB_MAPPING_CSV_PATH = config['csv']['sheet3'].replace('//', '/')
    STUDENT_LIST_CSV_PATH = "/home/comlab/soturon-system/data_sheets/raw/S_mail_list.csv"
    
    # --- URL CSVファイルのパス設定 ---
    ALL_URL_CSV_PATH = "/home/comlab/soturon-system/data_sheets/processed/all_url.csv"
    LAB_URL_CSV_PATH = "/home/comlab/soturon-system/data_sheets/processed/lab_url.csv"
    SESSION_URL_CSV_PATH = "/home/comlab/soturon-system/data_sheets/processed/session_url.csv"
    # ----------------------------------------
    
    # --- 承認CSVファイルのパス設定 ---
    APPROVAL_CSV_PATH = "/home/comlab/soturon-system/data_sheets/processed/sheet/sheet2.csv"
    # ----------------------------------------------------
    
except KeyError as e:
    print(f"🚨 エラー: config.iniの[csv]セクションにキー {e} が見つかりません。")
    sys.exit(1)
except Exception as e:
    print(f"🚨 エラー: config.iniファイルの読み込み中にエラーが発生しました: {e}")
    sys.exit(1)


# CSVのカラムインデックス (student.csvの構造)
IDX_SESSION_ID = 0
IDX_ROOM_NUM = 1
IDX_LAB_ID = 2
IDX_ORDER = 3
IDX_STUDENT_ID = 4 

S_MAIL_IDX_STUDENT_ID = 2

# sheet2.csv (承認情報) のカラムインデックス (提供されたデータ構造を仮定)
# 研究室ID,研究室名,学籍番号,Abstract承認,Thesis承認
APPROVAL_IDX_STUDENT_ID = 2 
APPROVAL_IDX_ABSTRACT = 3
APPROVAL_IDX_THESIS = 4


BASE_OUTPUT_DIR = "/home/comlab/soturon-system/output/tex"
BASE_PATH_ABST = "/home/comlab/Dropbox/Apps/abstsystem/crop/abst"
BASE_PATH_FULL = "/home/comlab/Dropbox/Apps/abstsystem/crop/full-text"

# スケジュール表のファイル名とディレクトリ設定
OUTPUT_SCHEDULE_BASE_FILENAME = "schedule_output.tex"
OUTPUT_SCHEDULE_LINK_FILENAME = "p_link_schedule_output.tex"
OUTPUT_SCHEDULE_DIR = os.path.join(BASE_OUTPUT_DIR, "schedule") 


def clean_up_tex_files(output_path: str):
    """ 指定されたパスのディレクトリにあるTeXの中間ファイルと最終PDFを削除する """
    target_dir = os.path.dirname(output_path)
    base_filename = os.path.basename(output_path).rsplit('.', 1)[0]
    
    # 削除対象の拡張子リスト
    extensions_to_delete = ['.aux', '.dvi', '.log', '.out', '.toc', '.pdf']

    # スケジュール表のディレクトリか、または概要集のディレクトリかによって削除対象を決定
    if 'schedule' in target_dir:
        # スケジュール表ディレクトリの場合、ベース名に一致するファイルのみを削除
        files_to_delete = [
            os.path.join(target_dir, base_filename + ext)
            for ext in extensions_to_delete
        ]
    else:
        # 概要集ディレクトリの場合、ベース名に一致するファイルのみを削除
        files_to_delete = [
            os.path.join(target_dir, base_filename + ext)
            for ext in extensions_to_delete
        ]

    deleted_count = 0
    for file_path in files_to_delete:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
                deleted_count += 1
            except OSError as e:
                print(f"⚠️ 削除失敗: {file_path} ({e})")
    
    if deleted_count > 0:
        print(f"🧹 TeX中間ファイル ({os.path.basename(target_dir)}): {deleted_count}件を削除しました。")


def try_read_simple_csv(file_path: str) -> List[List[str]]:
    """ 単純なCSVファイルを読み込むヘルパー関数 """
    data = []
    try:
        if not os.path.exists(file_path):
            print(f"⚠️ 警告: ファイルが見つかりません: {os.path.basename(file_path)}")
            return []
            
        with open(file_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.reader(f)
            data = list(reader)
            return data
    except Exception as e:
        raise Exception(f"{os.path.basename(file_path)} 読み込みエラー: {e}")


def load_and_merge_data() -> Tuple[List[Dict[str, str]], Set[str], Set[Tuple[str, str]]]:
    """ 3つのCSVファイルを読み込み、全ての発表枠データを結合する (承認済みフィルタリングは行わない) """
    
    # --- 1. sheet3.csv (研究室マッピング) の読み込み ---
    lab_map = {}
    
    try:
        lab_data_raw = try_read_simple_csv(LAB_MAPPING_CSV_PATH)
        if not lab_data_raw: 
            print("🚨 sheet3.csvデータが空です。研究室名結合はできません。")
            return [], set(), set()
            
        for i, row in enumerate(lab_data_raw):
            if i == 0: continue # ヘッダ行をスキップ
            if len(row) < 3: continue # カラムが足りない行はスキップ
            
            student_id = row[0].strip()
            lab_name = row[1].strip()
            if student_id: lab_map[student_id] = {'研究室名': lab_name, '名前': row[2].strip()}

        print(f"✅ CSV読み込み成功: {len(lab_map)}件の研究室データ (sheet3.csv)")

    except Exception as e:
        print(f"🚨 sheet3.csv エラー: {e}")
        return [], set(), set()
        
    # --- 2. sheet2.csv (承認情報) の読み込み ---
    approval_map = defaultdict(lambda: {'abst_approved': False, 'full_approved': False})
    
    try:
        approval_data_raw = try_read_simple_csv(APPROVAL_CSV_PATH)
        if not approval_data_raw: 
            print("⚠️ sheet2.csvデータが空です。承認情報なしとして処理を続行します。")
        else:
            for i, row in enumerate(approval_data_raw):
                # ヘッダ行、またはカラム数が足りない行はスキップ
                if i == 0: continue 
                if len(row) < APPROVAL_IDX_THESIS + 1: continue 
                
                student_id = row[APPROVAL_IDX_STUDENT_ID].strip()
                abst_status = row[APPROVAL_IDX_ABSTRACT].strip().upper()
                thesis_status = row[APPROVAL_IDX_THESIS].strip().upper()
                
                if student_id:
                    approval_map[student_id]['abst_approved'] = (abst_status == 'Y')
                    approval_map[student_id]['full_approved'] = (thesis_status == 'Y')

            print(f"✅ CSV読み込み成功: {len(approval_map)}件の承認データ (sheet2.csv)")

    except Exception as e:
        print(f"🚨 sheet2.csv エラー: {e}")
        pass 
    
    # --- 3. student.csv (セッション・発表順) の読み込み ---
    student_raw_data = try_read_simple_csv(STUDENT_CSV_PATH)
    print(f"✅ CSV読み込み成功: student.csv (全{len(student_raw_data)}行)")
    
    # --- 4. S_mail_list.csv (読み込むが、結合には使用しない) の読み込み ---
    student_id_name_raw = try_read_simple_csv(STUDENT_LIST_CSV_PATH)
    print(f"✅ CSV読み込み成功: S_mail_list.csv (全{len(student_id_name_raw)}行)")

    # --- 5. 全グループキーの抽出 (全セッション/研究室の生成を保証するため) ---
    all_session_room_keys = set()
    all_lab_names = set()
    
    for row in student_raw_data:
        if len(row) > IDX_ROOM_NUM and row[IDX_SESSION_ID].strip() and row[IDX_ROOM_NUM].strip():
            all_session_room_keys.add((row[IDX_SESSION_ID].strip(), row[IDX_ROOM_NUM].strip()))
            
        # student.csvに学生IDがあり、かつlab_mapに情報がある場合、研究室名を抽出
        if len(row) > IDX_STUDENT_ID and row[IDX_STUDENT_ID].strip():
            student_id_raw = row[IDX_STUDENT_ID].strip()
            if student_id_raw in lab_map:
                all_lab_names.add(lab_map[student_id_raw]['研究室名'])


    # --- 6. データの結合とフィルタリング (承認ステータスに関わらず、有効な発表枠はすべて含む) ---
    final_data = []
    skipped_count = 0
    
    for i in range(len(student_raw_data)):
        session_row = student_raw_data[i]

        if len(session_row) <= IDX_STUDENT_ID: skipped_count += 1; continue

        # 🔑 学籍番号の抽出 (student.csvのデータのみを信頼)
        student_id = session_row[IDX_STUDENT_ID].strip()
        
        # 🔴 学籍番号が空欄の場合は即スキップ
        if not student_id:
            skipped_count += 1; continue
        
        # 🔴 sheet3に研究室情報がない場合はスキップ (有効な発表枠ではない)
        if student_id not in lab_map:
            skipped_count += 1; continue
            
        # --- 承認済みチェック (情報のみマージ) ---
        is_abst_approved = approval_map[student_id]['abst_approved']
        is_full_approved = approval_map[student_id]['full_approved']
        # ---------------------------------------------------------------------------------
        
        # ✅ 結合成功 (承認ステータスに関わらず、有効な発表枠は全て含める)
        combined_data = {
            '学籍番号': student_id,
            'セッションID': session_row[IDX_SESSION_ID].strip(), '教室番号': session_row[IDX_ROOM_NUM].strip(),
            '研究室ID': session_row[IDX_LAB_ID].strip(), '発表順': session_row[IDX_ORDER].strip(),
            '研究室名': lab_map[student_id]['研究室名'], '名前': lab_map[student_id]['名前'],
            # --- 承認情報をマージ ---
            'abst_approved': is_abst_approved,
            'full_approved': is_full_approved,
            # -----------------------------
            '研究テーマ': '', '時間': '',
            '発表会場': f"発表会場({session_row[IDX_ROOM_NUM].strip()}) S{session_row[IDX_SESSION_ID].strip()}",
            'ハイパーリンクID': f"{session_row[IDX_ROOM_NUM].strip()}-S{session_row[IDX_SESSION_ID].strip()}",
        }
        final_data.append(combined_data)

    merged_data_count = len(final_data)
    skipped_count = len(student_raw_data) - merged_data_count 

    print(f"✅ 統合データ: {merged_data_count}件 (有効な発表枠を全て含む)。スキップされた発表枠: {skipped_count}件。")
    
    return final_data, all_lab_names, all_session_room_keys

# --- URLマップのロード関数 ---
def load_url_maps() -> Tuple[Dict[str, str], Dict[str, Dict[str, str]], Dict[str, Dict[str, str]]]:
    """ URL CSVを読み込み、それぞれのURLマップを生成する """
    
    all_url_map = {}
    lab_url_map = {}
    session_url_map = {}
    
    # 1. all_url.csv (全体版)
    all_url_data = try_read_simple_csv(ALL_URL_CSV_PATH)
    if all_url_data and len(all_url_data) > 1:
        for row in all_url_data[1:]:
            if len(row) >= 3:
                file_type = row[0].strip() # abst, full-text
                url = row[2].strip()
                if file_type and url:
                    all_url_map[file_type] = url
        print(f"✅ URL読み込み成功: 全体版URL ({len(all_url_map)}件)")
    else:
        print("⚠️ 警告: all_url.csvに有効なデータがありません。")
        
    # 2. lab_url.csv (研究室別)
    lab_url_data = try_read_simple_csv(LAB_URL_CSV_PATH)
    if lab_url_data and len(lab_url_data) > 1:
        for row in lab_url_data[1:]:
            if len(row) >= 4:
                lab_name = row[1].strip()
                abst_url = row[2].strip()
                full_url = row[3].strip()
                if lab_name:
                    lab_url_map[lab_name] = {'abst': abst_url, 'full': full_url}
        print(f"✅ URL読み込み成功: 研究室別URL ({len(lab_url_map)}件)")
    else:
        print("⚠️ 警告: lab_url.csvに有効なデータがありません。")

    # 3. session_url.csv (セッション・教室別)
    session_url_data = try_read_simple_csv(SESSION_URL_CSV_PATH)
    if session_url_data and len(session_url_data) > 1:
        for row in session_url_data[1:]:
            if len(row) >= 4:
                key = row[0].strip() # 教室-セッション (例: 4101-S1)
                abst_url = row[2].strip()
                full_url = row[3].strip()
                if key:
                    session_url_map[key] = {'abst': abst_url, 'full': full_url}
        print(f"✅ URL読み込み成功: セッション別URL ({len(session_url_map)}件)")
    else:
        print("⚠️ 警告: session_url.csvに有効なデータがありません。")

    return all_url_map, lab_url_map, session_url_map


# --- 概要集生成用の関数 ---

def generate_tex_content(student_data_list: List[Dict[str, str]], template_type: str) -> Tuple[str, List[Dict[str, str]]]:
    """ TeXファイルの内容を生成する。必要なPDFが存在し、かつ承認されている場合のみマージを行う。
        承認されていない学生のPDF挿入コードは生成されない。（目次のみ生成される）
        承認され、PDFが存在する学生のリスト (approved_students) を返す。
    """
    if not student_data_list:
        return "", [] 
        
    content = ""
    is_abst = ('abst' in template_type)
    path_base = BASE_PATH_ABST if is_abst else BASE_PATH_FULL
    title_suffix = "アブストラクト" if is_abst else "全文"; label_prefix = "page:abst" if is_abst else "page:full"
    approval_key = 'abst_approved' if is_abst else 'full_approved' 

    # ソートロジック
    if 'all' in template_type or 'lab' in template_type:
        sorted_data = sorted(student_data_list, key=lambda x: x.get('学籍番号', ''))
    else:
        sorted_data = sorted(
            student_data_list, 
            key=lambda x: (x.get('セッションID', 'z'), int(x.get('発表順', 999)) if x.get('発表順', '').isdigit() else 999)
        )
    
    approved_students = []

    for row in sorted_data:
        student_id = row['学籍番号']
        lab_name = row['研究室名']
        name = row['名前']
        session_id = row['セッションID']
        order = row['発表順']
        
        # 承認されていない学生はPDF挿入コードを生成しない
        if not row.get(approval_key, False):
            continue
        
        # --- PDFパスの処理 ---
        pdf_path_on_disk = os.path.join(path_base, student_id, f"{student_id}.pdf")

        if not os.path.exists(pdf_path_on_disk):
            print(f"⚠️ PDFファイルが見つかりません (承認済みだがファイルなし): {pdf_path_on_disk}")
            continue
        
        # TeXに渡すパスの生成
        pdf_path_for_tex = pdf_path_on_disk 
        # -----------------------------------
        
        section_title = f"[S{session_id}-{order}] {lab_name}: {student_id} {name} ({title_suffix})"
        
        # TeXの行末に空白が入らないように調整
        tex_snippet = f"""
% --- S{session_id}-{order}: {student_id} {lab_name} のPDF挿入 (承認済み) ---
\\clearpage
\\section*{{{section_title}}}
\\label{{{label_prefix}:{student_id}}}
\\includepdf[pages={{-}}, scale=1.0]{{{pdf_path_for_tex}}}
"""
        content += tex_snippet
        approved_students.append(row) # 承認され、PDFが存在する学生をリストに追加

    return content, approved_students


# --- URLマップを引数に追加し、URL埋め込みロジックを修正 (URL/文字化け対策) ---
def create_tex_file(
    output_path: str, content: str, approved_students: List[Dict[str, str]], template_type: str, collection_title: str, 
    all_url_map: Dict[str, str], lab_url_map: Dict[str, Dict[str, str]], session_url_map: Dict[str, Dict[str, str]],
    is_link_enabled: bool, 
    target_key: str = "" 
    ):
    """ TeXファイルのヘッダ/フッタを付加し、ファイルに書き出す 
        修正済み: approved_studentsが空の場合は学籍番号対応リストをスキップする
        🚨 修正: 令和X年度を2026年度に変更
    """
    
    is_abst = (template_type == 'abst' or 'abst' in output_path)
    pdf_subject = "卒論概要 (Abstract)" if is_abst else "卒論全文 (Full Text)"
    link_color = "blue" if is_abst else "red"
    label_prefix = "page:abst" if is_abst else "page:full"
    
    # --- URLの決定ロジック ---
    url_to_embed = ACCESS_URL
    url_label = "【メインURL】"
    
    if target_key == "" and 'all' in os.path.basename(os.path.dirname(os.path.dirname(output_path))):
        # 全体版
        url_key = 'abst' if is_abst else 'full-text'
        if url_key in all_url_map:
            url_to_embed = all_url_map[url_key]
            url_label = "【全体版共有リンク】"
    
    elif 'labs' in os.path.basename(os.path.dirname(os.path.dirname(output_path))) and target_key in lab_url_map:
        # 研究室別
        url_key = 'abst' if is_abst else 'full'
        if lab_url_map[target_key].get(url_key):
            url_to_embed = lab_url_map[target_key][url_key]
            url_label = f"【{target_key}研究室 共有リンク】"
            
    elif 'session' in os.path.basename(os.path.dirname(os.path.dirname(output_path))) and target_key in session_url_map:
        # セッション・教室別
        url_key = 'abst' if is_abst else 'full'
        if session_url_map[target_key].get(url_key):
            url_to_embed = session_url_map[target_key][url_key]
            url_label = f"【{target_key} 共有リンク】"
    
    # --------------------------
    
    # 🔤 文字化け/URLはみ出し対策の最終調整
    if is_link_enabled:
        hyperref_packages = r"""
\usepackage[dvipdfmx]{hyperref}
\usepackage{url}
\usepackage{grffile} 

\makeatletter 
\g@addto@macro{\UrlBreaks}{{\do\/\do\.\do\-\do\_\do\?\do\&\do\=\do\%\do\+}} 
\makeatother 

\urlstyle{same} 
\sloppy 

\hypersetup{
    colorlinks=true, linkcolor=""" + link_color + r""", urlcolor=cyan,
    pdftitle={{{collection_title}}}, pdfsubject={{{pdf_subject}}}, pdfauthor={{情報科学科}},
}
"""
        url_section = fr"""
% --- URL埋め込み領域 ---
\section*{{概要集アクセス情報}}
本概要集への Web アクセス URL は以下の通りです。

{{
    \raggedright 
    \Large\textbf{{{url_label}}}\par 
    \href{{{url_to_embed}}}{{\url{{{url_to_embed}}}}} 
}}
\vspace{{1cm}}
% ---------------------------------
"""
        
    else:
        hyperref_packages = r"""
\usepackage{grffile} 
"""
        url_section = fr"""
% --- URL情報はリンクなしバージョンでは省略 ---
"""
    
    # --- 卒論発表日時セクションの追加 ---
    presentation_date_section = r"""
\section*{卒論発表日時}
\large
\textbf{2026年度 卒業論文発表会: 2/16, 2/17}
\normalsize
\vspace{1cm}
"""

    # --- 学籍番号対応リストの生成 (approved_studentsが空でなければ生成) ---
    student_id_section = ""
    if approved_students:
        student_id_list = []
        # ソート順: 学籍番号順 or セッション・発表順
        if 'all' in template_type or 'lab' in template_type:
            sorted_students = sorted(approved_students, key=lambda x: x.get('学籍番号', ''))
        else:
            sorted_students = sorted(
                approved_students, 
                key=lambda x: (x.get('セッションID', 'z'), int(x.get('発表順', 999)) if x.get('発表順', '').isdigit() else 999)
            )
            
        for student in sorted_students:
            student_id = student['学籍番号']
            # リンク有効時はハイパーリンクを、無効時はページ参照を表示
            if is_link_enabled:
                item = fr'\item {student_id}: \hyperlink{{{label_prefix}:{student_id}}}{{PDFページ}}'
            else:
                # \pageref{}を使用するためには、二度コンパイルが必要
                item = fr'\item {student_id}: PDFページ (\pageref{{{label_prefix}:{student_id}}})'
            student_id_list.append(item)
            
        student_id_section = r"""
\clearpage
\section*{学籍番号と掲載ページの対応}
\small
\begin{itemize}
    \setlength{\itemsep}{1pt}
    \setlength{\parskip}{0pt}
""" + "\n".join(student_id_list) + r"""
\end{itemize}
\normalsize
\clearpage
"""
    # ----------------------------------------


    tex_header_raw = rf"""% Auto Generated TeX File ({'Link Enabled' if is_link_enabled else 'No Link'})
\documentclass[a4paper, 11pt, uplatex, dvipdfmx]{{jsarticle}} 
\usepackage{{graphicx}} 
\usepackage{{pdfpages}}
""" + hyperref_packages + rf"""
\usepackage{{amsmath}} 

\begin{{document}}
\title{{{collection_title}}}
\author{{情報科学科}}
\date{{\today}}
\maketitle
\clearpage 

""" + url_section + presentation_date_section + rf"""

\tableofcontents
""" + student_id_section + rf"""
% --- 自動生成された学生のPDF挿入部分 ---
"""
    tex_footer = """
% --- ファイルの終わり ---
\\end{document}
"""
    # lstrip() で先頭の空白・改行を厳密に除去
    full_tex_content = tex_header_raw.lstrip() + content + tex_footer
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(full_tex_content)
    print(f"✅ TeXファイル生成: {output_path}")
# -------------------------------------------------------------


# --- スケジュール表生成用の関数 ---

def make_column1_schedule(f, row: Dict[str, str]):
    if row.get('発表順') == '1':
        f.write('\\hline\n')
    if row.get('発表順') and row['発表順'].isdigit() and int(row['発表順']) % 2 == 0:
        f.write('\\rowcolor[gray]{0.8}\n')
    
    f.write(row.get('発表順', '') + '&')

def make_column2_schedule(f, row: Dict[str, str]):
    f.write(row.get('研究テーマ', '') + '&')

def make_column3_schedule(f, row: Dict[str, str], is_link_enabled: bool):
    student_id = row.get('学籍番号', '')
    is_abst_approved = row.get('abst_approved', False)
    is_full_approved = row.get('full_approved', False)

    column3_str = ''
    
    if is_link_enabled and is_abst_approved:
        # Abstractが承認済みでリンク有効ならハイパーリンクを追加
        column3_str += '\\hyperlink{page:abst:' + student_id + '}{概要}'
    else:
        column3_str += '概要' # 承認の有無に関わらずリンクなしテキスト

    if is_link_enabled and is_full_approved:
        # Full Textが承認済みでリンク有効なら論文リンクを追加
        if column3_str:
            column3_str += '\\hspace{1pt}'
            
        paper_url = 'https://your-paper-repo.com/full-text/' + student_id
        column3_str += '\\href{' + paper_url + '}{\\underline{論文リンク}}' 
    elif not is_link_enabled and is_full_approved:
        # リンク無効だが承認済みの場合、リンクなしの「論文」テキスト
        if column3_str:
            column3_str += '\\hspace{1pt}'
        column3_str += '論文'
        
    f.write(column3_str + '&')

def generate_schedule_tex(student_data: List[Dict[str, str]], is_link_enabled: bool):
    """ スケジュール表のTeXファイルを生成する 
        🚨 修正: 令和X年度を2026年度に変更
    """
    
    schedule_groups = defaultdict(list)
    for row in student_data:
        group_key = (row['教室番号'], row['セッションID'])
        schedule_groups[group_key].append(row)
        
    os.makedirs(OUTPUT_SCHEDULE_DIR, exist_ok=True)
    
    # ファイル名決定
    filename = OUTPUT_SCHEDULE_LINK_FILENAME if is_link_enabled else OUTPUT_SCHEDULE_BASE_FILENAME
    output_path = os.path.join(OUTPUT_SCHEDULE_DIR, filename)

    print(f"スケジュール表 {filename}を生成中です...")
    
    # クリーンアップ
    clean_up_tex_files(output_path)
    
    with open(output_path, "w", encoding='utf-8') as f:
        # TeXヘッダの調整: リンク有効時のみhyperrefを読み込む
        hyperref_package = '\\usepackage{hyperref}\n' if is_link_enabled else ''
        
        f.write(f"""% Auto Generated Schedule TeX File ({'Link Enabled' if is_link_enabled else 'No Link'})
\\documentclass[9pt,a4j,papersize,dvipdfmx]{{jreport}}
{hyperref_package}

\\input{{形式.tex}}
\\begin{{document}}

% --- 卒論発表日時情報を追加 ---
\\begin{{center}}
\\Large
\\textbf{{2026年度 卒業論文発表会: 2/16, 2/17}}
\\par
\\vspace{{0.5cm}}
\\end{{center}}
% ----------------------------------------

%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
% 表紙出力
%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
\\input{{表紙.tex}}
%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
\\input{{目次.tex}}
""")

        f.write('\\fontsize{10pt}{15pt}\\selectfont\n'
                '\\begin{center}\n')
        
        first_group = True
        sorted_groups = sorted(schedule_groups.items())

        if student_data:
            for group_key, group_data in sorted_groups:
                
                if not group_data:
                    continue
                    
                sorted_group_data = sorted(group_data, key=lambda x: int(x.get('発表順', 999)))
                
                if not first_group:
                     f.write('\input{end_schedule_tabular.tex}\n'
                             '\input{terminate_schedule_tabular_page.tex}\n')
                
                f.write('\input{start_schedule_tabular.tex}\n')
                first_group = False

                header_str = f"{group_key[0]}-S{group_key[1]}"
                # リンク有効時のみハイパーターゲットを追加
                if is_link_enabled:
                    f.write(f'\\hypertarget{{{header_str}}}{{{header_str}}}&{sorted_group_data[0].get("発表会場", "")} 9:30 -,,,,\n') 
                else:
                    f.write(f'{header_str}&{sorted_group_data[0].get("発表会場", "")} 9:30 -,,,,\n')
                
                f.write('司会,タイムキーパー,,,,\\\\\n') 
                f.write('時間,研究テーマ,学籍番号,名前,研究室ID,,研究室\\\\\n') 

                for row in sorted_group_data:
                    make_column1_schedule(f, row)
                    make_column2_schedule(f, row)
                    make_column3_schedule(f, row, is_link_enabled) # リンクフラグを渡す
                    
                    f.write(row.get('学籍番号', '') + '&')
                    f.write(row.get('名前', '') + '&')
                    f.write(row.get('研究室名', ''))
                    f.write('\\\\\n')

            f.write('\input{end_schedule_tabular.tex}\n'
                    '\input{terminate_schedule_tabular_page.tex}\n')

        f.write('\\end{center}\n'
                '\\end{document}\n')

    print(f"✅ スケジュール表 {filename} が生成されました。")


def main():
    # データのロードと結合
    student_data, all_lab_names, all_session_room_keys = load_and_merge_data()
    
    # --- URLマップのロード ---
    all_url_map, lab_url_map, session_url_map = load_url_maps()
    # ---------------------------------
    
    # 統合データからグループを再構築 (有効な発表枠の学生のみ)
    lab_groups = defaultdict(list)
    session_room_groups = defaultdict(list) 
    
    for row in student_data:
        lab_groups[row['研究室名']].append(row)
        session_room_key = (row['セッションID'], row['教室番号'])
        session_room_groups[session_room_key].append(row)

    # 1. 概要集の生成 (リンク付き/なしの計12種類)
    print("\n--- 1. 概要集 (All, Labs, Session/Room) の生成 ---")
    
    # 全体
    print("\n[全体版]")
    # リンク付き
    output_path_all_abst_link = os.path.join(BASE_OUTPUT_DIR, 'all', 'p_link_all_abst_template.tex')
    content_all_abst_link, approved_all_abst = generate_tex_content(student_data, 'abst')
    clean_up_tex_files(output_path_all_abst_link)
    create_tex_file(output_path_all_abst_link, content_all_abst_link, approved_all_abst, 'abst', 
                    "2026年度 卒業論文 概要集 (全体)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                    is_link_enabled=True, target_key="")

    output_path_all_full_link = os.path.join(BASE_OUTPUT_DIR, 'all', 'p_link_all_full-text_template.tex')
    content_all_full_link, approved_all_full = generate_tex_content(student_data, 'full')
    clean_up_tex_files(output_path_all_full_link)
    create_tex_file(output_path_all_full_link, content_all_full_link, approved_all_full, 'full', 
                    "2026年度 卒業論文 全文概要集 (全体)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                    is_link_enabled=True, target_key="")
                    
    # リンクなし
    output_path_all_abst = os.path.join(BASE_OUTPUT_DIR, 'all', 'all_abst_template.tex')
    content_all_abst, approved_all_abst = generate_tex_content(student_data, 'abst')
    clean_up_tex_files(output_path_all_abst)
    create_tex_file(output_path_all_abst, content_all_abst, approved_all_abst, 'abst', 
                    "2026年度 卒業論文 概要集 (全体)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                    is_link_enabled=False, target_key="")
    
    output_path_all_full = os.path.join(BASE_OUTPUT_DIR, 'all', 'all_full-text_template.tex')
    content_all_full, approved_all_full = generate_tex_content(student_data, 'full')
    clean_up_tex_files(output_path_all_full)
    create_tex_file(output_path_all_full, content_all_full, approved_all_full, 'full', 
                    "2026年度 卒業論文 全文概要集 (全体)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                    is_link_enabled=False, target_key="")


    # 研究室別 
    print("\n[研究室別]")
    if all_lab_names:
        for lab_name in all_lab_names:
            lab_students = lab_groups.get(lab_name, []) 
            lab_output_dir = os.path.join(BASE_OUTPUT_DIR, 'labs', lab_name)
            os.makedirs(lab_output_dir, exist_ok=True)
            
            # リンク付き
            output_path_lab_abst_link = os.path.join(lab_output_dir, 'p_link_lab_abst_template.tex')
            content_lab_abst_link, approved_lab_abst_link = generate_tex_content(lab_students, 'abst')
            clean_up_tex_files(output_path_lab_abst_link)
            create_tex_file(output_path_lab_abst_link, content_lab_abst_link, approved_lab_abst_link, 'abst', 
                            f"2026年度 卒業論文 概要集 ({lab_name}研究室)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                            is_link_enabled=True, target_key=lab_name)
            
            output_path_lab_full_link = os.path.join(lab_output_dir, 'p_link_lab_full-text_template.tex')
            content_lab_full_link, approved_lab_full_link = generate_tex_content(lab_students, 'full')
            clean_up_tex_files(output_path_lab_full_link)
            create_tex_file(output_path_lab_full_link, content_lab_full_link, approved_lab_full_link, 'full', 
                            f"2026年度 卒業論文 全文概要集 ({lab_name}研究室)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                            is_link_enabled=True, target_key=lab_name)
                            
            # リンクなし
            output_path_lab_abst = os.path.join(lab_output_dir, 'lab_abst_template.tex')
            content_lab_abst, approved_lab_abst = generate_tex_content(lab_students, 'abst')
            clean_up_tex_files(output_path_lab_abst)
            create_tex_file(output_path_lab_abst, content_lab_abst, approved_lab_abst, 'abst', 
                            f"2026年度 卒業論文 概要集 ({lab_name}研究室)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                            is_link_enabled=False, target_key=lab_name)
            
            output_path_lab_full = os.path.join(lab_output_dir, 'lab_full-text_template.tex')
            content_lab_full, approved_lab_full = generate_tex_content(lab_students, 'full')
            clean_up_tex_files(output_path_lab_full)
            create_tex_file(output_path_lab_full, content_lab_full, approved_lab_full, 'full', 
                            f"2026年度 卒業論文 全文概要集 ({lab_name}研究室)", all_url_map, lab_url_map, session_url_map, # 🚨 修正
                            is_link_enabled=False, target_key=lab_name)
    else:
        print("❌ 研究室別: 有効な発表枠の学生が0名のため、生成できませんでした。")


    # セッション・教室別 
    print("\n[セッション・教室別]")
    if all_session_room_keys:
        for (session_id, room_num) in all_session_room_keys:
            sr_students = session_room_groups.get((session_id, room_num), []) 
            folder_name = f"S{session_id.strip()}_R{room_num.strip()}"
            collection_title = f"2026年度 卒業論文 概要集 (セッション {session_id} 教室 {room_num})" # 🚨 修正
            target_key = f"{room_num.strip()}-S{session_id.strip()}" 
            
            session_output_dir = os.path.join(BASE_OUTPUT_DIR, 'session', folder_name)
            os.makedirs(session_output_dir, exist_ok=True)
            
            # リンク付き
            output_path_session_abst_link = os.path.join(session_output_dir, 'p_link_session_abst_template.tex')
            content_session_abst_link, approved_session_abst_link = generate_tex_content(sr_students, 'abst')
            clean_up_tex_files(output_path_session_abst_link)
            create_tex_file(output_path_session_abst_link, content_session_abst_link, approved_session_abst_link, 'abst', 
                            collection_title, all_url_map, lab_url_map, session_url_map, 
                            is_link_enabled=True, target_key=target_key)
            
            output_path_session_full_link = os.path.join(session_output_dir, 'p_link_session_full-text_template.tex')
            content_session_full_link, approved_session_full_link = generate_tex_content(sr_students, 'full')
            clean_up_tex_files(output_path_session_full_link)
            create_tex_file(output_path_session_full_link, content_session_full_link, approved_session_full_link, 'full', 
                            collection_title, all_url_map, lab_url_map, session_url_map, 
                            is_link_enabled=True, target_key=target_key)

            # リンクなし
            output_path_session_abst = os.path.join(session_output_dir, 'session_abst_template.tex')
            content_session_abst, approved_session_abst = generate_tex_content(sr_students, 'abst')
            clean_up_tex_files(output_path_session_abst)
            create_tex_file(output_path_session_abst, content_session_abst, approved_session_abst, 'abst', 
                            collection_title, all_url_map, lab_url_map, session_url_map, 
                            is_link_enabled=False, target_key=target_key)
            
            output_path_session_full = os.path.join(session_output_dir, 'session_full-text_template.tex')
            content_session_full, approved_session_full = generate_tex_content(sr_students, 'full')
            clean_up_tex_files(output_path_session_full)
            create_tex_file(output_path_session_full, content_session_full, approved_session_full, 'full', 
                            collection_title, all_url_map, lab_url_map, session_url_map, 
                            is_link_enabled=False, target_key=target_key)
    else:
          print("❌ セッション・教室別: student.csvに有効なセッション情報がないため、生成できませんでした。")


    # 2. スケジュール表の生成
    print("\n--- 2. スケジュール表の生成 (リンク付き/なし) ---")
    
    # リンク付き
    generate_schedule_tex(student_data, is_link_enabled=True)
    
    # リンクなし
    generate_schedule_tex(student_data, is_link_enabled=False)
    
    print("\n🎉 全てのTeXファイル生成処理とクリーンアップが完了しました。")

if __name__ == "__main__":
    main()