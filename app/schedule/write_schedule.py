#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import configparser
import pandas as pd
from collections import defaultdict
import sys
import os
import csv
import re

# ==============================
# 設定ファイルの読み込みとパス設定
# ==============================
config = configparser.ConfigParser()
config.read("../../config/config.ini")

# パスの取得
try:
    STUDENT_CSV = config["csv"]["student"] # 最終出力ファイル（概要集用）
    SHEET1_CSV = config["csv"]["sheet1"] # 手入力後のインプットファイル
    # S_MAIL_LISTから学籍番号と研究室IDのマッピングを取得
    S_MAIL_LIST = config["csv"]["S_list"]
except KeyError as e:
    print(f"Error: config.iniから必要なキーが見つかりません: {e}", file=sys.stderr)
    sys.exit(1)


# 📝 学籍番号から研究室IDへのマッピングを作成する関数
def create_student_lab_id_map(s_path):
    """
    S_mail_list.csv から { '学籍番号': '研究室ID' } のマッピングを作成する
    """
    student_id_to_lab_id = {} 
    
    try:
        with open(s_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 4:
                    # row[2]: 学籍番号, row[3]: 研究室ID
                    student_id = row[2].strip()
                    lab_id = row[3].strip()
                    student_id_to_lab_id[student_id.upper()] = lab_id
    except Exception as e:
        print(f"Error reading S_mail_list.csv for mapping: {e}", file=sys.stderr)
    
    return student_id_to_lab_id

# ==============================
# メイン処理
# ==============================
def main():
    print('write_schedule.py (student.csv生成) を実行中です')
    
    # 学籍番号から研究室IDへのマッピングを取得
    student_id_to_lab_id = create_student_lab_id_map(S_MAIL_LIST)

    # データ読み込み (手入力後の SHEET1)
    try:
        # sheet1_data: A列(0):発表順, B列(1):研究テーマ, C列(2):学籍番号, D列(3):名前, E列(4):研究室ID
        sheet1_data = pd.read_csv(SHEET1_CSV, header=None, dtype='object').fillna('').values.tolist()
    except Exception as e:
        print(f"Error reading SHEET1_CSV: {e}", file=sys.stderr)
        sys.exit(1)

    # --- SHEET1から学生スケジュールを復元 ---
    
    new_student_data = [] 
    
    current_session_id = None
    current_room = None
    
    # sheet1_dataをループし、セッション情報と学生情報を抽出
    for row in sheet1_data:
        # セッションヘッダー行: [ROOM-S{session_id}, 発表会場(ROOM) ..., None, ...] を検出
        if len(row) > 0 and isinstance(row[0], str) and re.match(r'.*-S\d+', row[0]):
            session_room_str = row[0].split('-S')
            current_room = session_room_str[0]
            current_session_id = session_room_str[1]
            continue
        
        # 学生行: A列(0):発表順, C列(2):学籍番号, E列(4):研究室ID を抽出
        if (len(row) > 4 and str(row[0]).isdigit() 
            and isinstance(row[2], str) and row[2].strip() != ''):
            
            sequential_num = str(int(float(row[0]))) # 発表順 (A列)
            student_id = row[2].strip().upper() # 手入力された学籍番号 (C列)
            lab_id_from_sheet = row[4].strip() # 枠に割り当てられた研究室ID (E列)
            
            if current_session_id is not None and current_room is not None:
                
                # 学籍番号をキーに、S_mail_listから正しい研究室IDを取得
                lab_id_final = student_id_to_lab_id.get(student_id, lab_id_from_sheet) 
                
                # 最終的なデータ形式: セッションID, 教室名, 研究室ID, 発表順, 学籍番号
                new_student_data.append([
                    current_session_id,
                    current_room,
                    lab_id_final,
                    sequential_num,
                    student_id
                ])
    
    # --- student.csv に書き込み ---
    
    # ソート (セッションID、教室名、発表順の順でソート)
    def sort_key(element): 
        # 要素: [セッションID(0), 教室名(1), 研究室ID(2), 発表順(3), 学籍番号(4)]
        return (int(element[0]), str(element[1]), int(element[3]))

    sorted_student_data = sorted(new_student_data, key=sort_key)

    # student.csv (5列) に書き込み
    with open(STUDENT_CSV, "w", encoding="utf-8") as f:
        writer = csv.writer(f)
        for row in sorted_student_data:
            writer.writerow(row)
            
    print(f"✅ 概要集作成用の学生スケジュールをファイルに書き込みました: {STUDENT_CSV} ({len(sorted_student_data)}件)")

    print('write_schedule.py 実行終了')

if __name__ == "__main__":
    main()