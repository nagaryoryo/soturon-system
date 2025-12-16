#!/usr/bin/env python
# _*_ coding: utf-8 _*_

import configparser
import os
import re
import sys
import csv
import pandas as pd
from collections import OrderedDict, defaultdict

# ==============================
# 設定ファイルの読み込みとパス設定
# ==============================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, '../../config/config.ini')

config = configparser.ConfigParser()
if not os.path.exists(CONFIG_PATH):
    print(f"Error: Config file not found at {CONFIG_PATH}", file=sys.stderr)
    sys.exit(1)

config.read(CONFIG_PATH)

try:
    SSAP = config['path']['schedule_system_all']
    # 📝 STUDENT_CSVは使用しないが定義は残す
    STUDENT_CSV = config["csv"]["student"] 
    TEACHER_CSV = config["csv"]["teacher"] # TEACHER_CSVを使用
    SOL_FILE = config["solver"]["cplex_result"]
    SHEET1_CSV = config["csv"]["sheet1"]
    SHEET3_CSV = config["csv"]["sheet3"]
    LAB_NAME_CSV = config["csv"]["lab_name"]
    SESSION_CSV = config["csv"]["session_info"]  
    S_MAIL_LIST = config["csv"]["S_list"]
except KeyError as e:
    print(f"Error: config.iniから必要なキーが見つかりません: {e}", file=sys.stderr)
    sys.exit(1)

if not os.path.isdir(SSAP):
    print(f"Error: 作業ディレクトリが見つかりません: {SSAP}", file=sys.stderr)
    sys.exit(1)
os.chdir(SSAP)

# ==============================
# 研究室IDと連番から学籍番号へのマッピングを作成 (SHEET3作成用に流用)
# ==============================

def create_student_info_map(s_path, lab_path):
    """
    S_mail_list.csv と lab_name.csv から { '学籍番号': {'名前': ..., '研究室ID': ..., '研究室名': ...} } のマッピングを作成する
    """
    lab_id_to_name = {}
    
    # 1. 研究室ID -> 研究室名 のマッピングを作成
    try:
        with open(lab_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            for idx, row in enumerate(reader):
                if row:
                    lab_id = str(idx + 1)
                    lab_id_to_name[lab_id] = row[0].strip()
    except Exception as e:
        print(f"Error reading lab_name.csv: {e}", file=sys.stderr)
    
    # 2. S_mail_list.csv から学籍番号の情報を抽出
    data_wks3 = []
    try:
        with open(s_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 4:
                    student_id = row[2].strip().upper()
                    lab_id = row[3].strip()
                    name = row[1].strip()
                    lab_name = lab_id_to_name.get(lab_id, '研究室名不明')
                    
                    # SHEET3 (VLOOKUP参照元) 用のデータを作成
                    data_wks3.append([student_id, lab_name, name])
    except Exception as e:
        print(f"Error reading S_mail_list.csv for mapping: {e}", file=sys.stderr)
    
    return data_wks3


# ==============================
# メイン処理
# ==============================

def main():
    # 📝 修正: SHEET3 (マッピングシート) をここで作成・出力
    data_wks3 = create_student_info_map(S_MAIL_LIST, LAB_NAME_CSV)
    
    # SHEET3の出力
    columns_wks3 = ["学籍番号", "研究室名", "名前"]
    pd.DataFrame(data_wks3, columns=columns_wks3).to_csv(SHEET3_CSV, index=False, header=True, encoding="utf-8-sig")
    print(f"✅ SHEET3 (学籍番号マッピング) をファイルに書き込みました: {SHEET3_CSV}")


    try:
        with open(SOL_FILE, "r", encoding="utf-8") as f:
            schedule_data = f.read()
    except FileNotFoundError:
        print(f"Error: CPLEXの解ファイルが見つかりません: {SOL_FILE}", file=sys.stderr)
        return

    teachers_schedule = []
    students_schedule_raw = [] 

    # --- 教師スケジュール (c 変数) を抽出 ---
    # c(セッションID, 教室名, 研究室ID)
    teacher_pattern = r'<variable name="(c\([^)]+\))"[^>]*value="(1|0\.9[^"]*)"/>'
    for match in re.finditer(teacher_pattern, schedule_data):
        var_name = match.group(1)
        cleaned_data = var_name.replace("c(", "")
        cleaned_data = cleaned_data.replace(")", "\n")
        teachers_schedule.append(cleaned_data)

    # --- 学生スケジュール (x 変数) を抽出 ---
    # x(学生ID(L-k), セッションID, 教室名, 発表順)
    student_pattern = r'<variable name="(x\([^)]+\))"[^>]*value="(1|0\.9[^"]*)"/>'
    
    for match in re.finditer(student_pattern, schedule_data):
        var_name = match.group(1)
        
        if not re.search(r'e-.*|-1.*', var_name):
            temp_var_name = var_name.replace("~", "-") 
            cleaned_list = temp_var_name.replace("x(", "").replace("&apos;", "").replace(")", "").split(',')
            
            if len(cleaned_list) == 4:
                students_schedule_raw.append(cleaned_list)


    # --- 学生スケジュール (SHEET1用) に整形 ---
    students_schedule_sheet1_raw = []

    for row_list in students_schedule_raw:
        # row_list: [学生ID(L-k), セッションID, 教室名, 発表順]
        student_l_k_key = row_list[0].strip()
        session_id = row_list[1].strip()
        room_name = row_list[2].strip()
        sequential_num = row_list[3].strip() 
        
        # マッピングキーから研究室IDを抽出
        lab_id_match = re.match(r'(\d+)-\d+', student_l_k_key)
        lab_id = lab_id_match.group(1) if lab_id_match else ""

        # 最終的なデータ形式: [セッションID, 教室名, 発表順, 研究室ID]
        students_schedule_sheet1_raw.append([session_id, room_name, sequential_num, lab_id])


    # --- SHEET1の生成 (学生発表枠) ---
    # ... (SHEET1の生成ロジックは前の回答と同じ)

    # ソートキー関数 (SHEET1用)
    def sort_key_session(element): return int(element[0])
    def sort_key_class(element): return str(element[1]) 
    def sort_key_order(element): return int(element[2])

    # 学生スケジュール (SHEET1用) をソート
    MSt = sorted(students_schedule_sheet1_raw, key=sort_key_session)
    MSt_c = sorted(MSt, key=sort_key_class)
    MStc_o = sorted(MSt_c, key=sort_key_order)
    
    # セッション/教室 ごとにグループ化
    session_room_groups = defaultdict(list)
    for row in MStc_o:
        session_id = row[0]
        room = row[1]
        session_room_groups[(session_id, room)].append(row)

    data_wks1 = []
    columns_wks1 = ["A", "B", "C", "D", "E", "F", "G"]
    
    # session_info.csvを読み込み
    try:
        session_list = pd.read_csv(SESSION_CSV)
        session_list['発表日'] = session_list['発表日時'].str.split().str[0]
        session_list['発表時間'] = session_list['発表日時'].str.split().str[1] + ' ' + session_list['発表日時'].str.split().str[2]
    except Exception as e:
        print(f"Error reading session_info.csv: {e}", file=sys.stderr)
        session_list = pd.DataFrame() 

    # 教師スケジュールを辞書に変換 { (セッションID, 教室名): 研究室ID }
    teacher_map = {}
    for row in teachers_schedule:
        parts = row.strip().split(',')
        if len(parts) >= 3:
            teacher_map[(parts[0], parts[1])] = parts[2] 
            
    # セッション/教室 ごとの処理
    for (session_id, room) in sorted(session_room_groups.keys()):
        
        students = session_room_groups[(session_id, room)]
        session_info = session_list.iloc[int(session_id) - 1] if not session_list.empty and int(session_id) <= len(session_list) else {'発表日': '不明', '発表時間': '不明'}
        teacher_id = teacher_map.get((session_id, room), '不明')

        # --- SHEET1 ヘッダー生成 ---
        start_row_index = len(data_wks1)
        presen_time = session_info['発表時間'].split()[0] if '発表時間' in session_info else '不明'
        
        data_wks1.extend([
            [None]*7,
            [f"{room}-S{session_id}", f"発表会場({room}) {session_info['発表日']} {session_info['発表時間']}", None, None, None, None, None],
            ["司会", teacher_id, "タイムキーパー", None, None, None, None],
            [f"{presen_time}", "研究テーマ", "学籍番号", "名前", "研究室ID", None, "研究室"]
        ])

        # 学生ごとの行追加 (発表枠)
        for idx, student in enumerate(students, start=1):
            lab_id = student[3]
            sequential_num = student[2]
            
            excel_row = start_row_index + 4 + idx 

            data_wks1.append([
                sequential_num, # A列: 発表番号
                None,           # B列: 研究テーマ (手動入力用)
                None,           # C列: 学籍番号 (手動入力用)
                f"=VLOOKUP(C{excel_row},'SHEET3'!A:C,3,FALSE)", # D列: 名前
                lab_id,         # E列: 研究室ID (枠のID)
                None,           # F列:
                f"=VLOOKUP(C{excel_row},'SHEET3'!A:C,2,FALSE)" # G列: 研究室名
            ])

    # SHEET1: スケジュール本体 (7列)
    pd.DataFrame(data_wks1, columns=columns_wks1).to_csv(SHEET1_CSV, index=False, header=False, encoding="utf-8-sig")
    print(f"✅ SHEET1 (発表枠) をファイルに書き込みました: {SHEET1_CSV}")

    # --- 教師スケジュールをファイルに書き込み ---
    # 📝 修正: TEACHER_CSVの書き込み
    with open(TEACHER_CSV, "w", encoding="utf-8") as f:
        te_sort = sorted(teachers_schedule, key=lambda x: str(x.split(",")[1])) # 教室名でソート
        f.writelines(te_sort)
        print(f"✅ 教師スケジュールをファイルに書き込みました: {TEACHER_CSV}")

    print("✅ スケジュールの初期書き込みが完了しました")

if __name__ == "__main__":
    main()