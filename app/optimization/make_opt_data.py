# /usr/bin/env python
# _*_ coding: utf-8 _*_

import configparser
import csv
import itertools
import sys
import re
import pandas as pd
from collections import OrderedDict
import os
import math

# --- 設定ファイルの読み込み ---
config = configparser.ConfigParser()
# パスは実行環境に合わせて変更してください
# config.iniの場所がPythonファイルに対して相対パスで指定されていると仮定
config.read("../../config/config.ini")

# スケジュール設定情報
ROOM_NUMBERS = ['4101', '4102', '4103']
SLOT_LIMIT = 6 # 発表枠上限
SLOT_NUMBERS = list(range(1, SLOT_LIMIT + 1))

# --- パス設定 (config.iniから取得) ---
try:
    SSAP = config["path"]["schedule_system_all"]
    DATAFILE = config["solver"]["data"]

    # config.iniからパスを読み込み
    LAB_NAME = config["csv"]["lab_name"] # 参照は残すが、書き込みはしない
    LAB_NAME_SHORT = config["csv"]["lab_name_short"]
    PREV_STUDENT = config["csv"]["prev_student"]
    PREV2_STUDENT = config["csv"]["prev2_student"]
    SCHEDULE_LIST = config["csv"]["schedule_list"]
    SESSION_INFO = config["csv"]["session_info"]

    # S_mail_list のパス (config.iniにないため、絶対パスで定義)
    S_MAIL_LIST = '/home/comlab/soturon-system/data_sheets/raw/S_mail_list.csv'

except KeyError as e:
    print(f"Error: config.iniから必要なキーが見つかりません: {e}", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------
# --- ユーティリティ関数 ---
# ---------------------------------------------

def pattern(csvname, sessions):
    """
    過去のスケジュールデータから、同一セッション・同一部屋に割り当てられた
    研究室ID（旧ID）のペア（組み合わせ）を抽出する。
    CSVの3列目から研究室IDのみを抽出するように修正。
    """
    past = []
    result = [[] for _ in range(len(ROOM_NUMBERS) * len(sessions))]
    pair = []

    try:
        # NOTE: 過去データCSVのエンコーディングがUTF-8であることを想定
        with open(csvname, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            past = list(reader)
    except FileNotFoundError:
        print(f"警告: ファイルが見つかりません: {csvname}", file=sys.stderr)
        return []

    sch = []
    for i in range(len(past)):
        if len(past[i]) < 3:
            continue

        # 3列目 (インデックス 2) から研究室IDのみを抽出
        full_id_str = past[i][2].strip()
        match = re.match(r'(\d+)', full_id_str)
        if not match:
            continue # 研究室IDが抽出できなければスキップ

        lab_id_str = match.group(1)
        current_data = [past[i][0].strip(), past[i][1].strip(), lab_id_str]

        if not sch or current_data != sch[-1]:
            sch.append(current_data)

    for schedule in sch:
        found = False
        for rn, room in enumerate(ROOM_NUMBERS):
            if room in schedule[1]:
                for s, session in enumerate(sessions):
                    if session in schedule[0]:
                        index = rn * len(sessions) + s
                        result[index].append(schedule[2])
                        found = True
                        break
                if found:
                    break

    for res in result:
        unique_labs = list(set(res))
        pair.extend(list(itertools.combinations(unique_labs, 2)))

    return list(set(pair))

# ❌ 削除: get_lab_id_map関数（マッピングと除外の機能）を削除

# ---------------------------------------------
# --- メイン処理 ---
# ---------------------------------------------
def main():
    # schedule.csv の読み込み時に空欄を 0 として扱う
    try:
        # 1. schedule.csv の読み込み (空欄を 0 として読み込む)
        schedule_df = pd.read_csv(SCHEDULE_LIST, encoding='utf-8').fillna(0)
    except Exception as e:
        print(f"Error: schedule.csv の読み込み中にエラーが発生しました: {e}", file=sys.stderr)
        return

    try:
        # 2. session_info.csv の読み込み
        session_df = pd.read_csv(SESSION_INFO, encoding='utf-8')
    except Exception as e:
        print(f"Error: session_info.csv の読み込み中にエラーが発生しました: {e}", file=sys.stderr)
        return


    # --- セッション数の動的な取得 ---
    attendance_cols = [col for col in schedule_df.columns if col.startswith("S") and col[1:].isdigit()]

    SESSIONS = [col.lstrip('S') for col in attendance_cols]
    NUM_SESSIONS = len(SESSIONS)
    if NUM_SESSIONS == 0:
        print("Error: schedule.csvからセッション情報 (S1, S2, ...) を取得できませんでした。", file=sys.stderr)
        return

    # 発表枠上限 (param u) のリストを動的に生成
    limits = [SLOT_LIMIT] * NUM_SESSIONS

    # groupedを作成
    grouped = schedule_df.groupby("研究室ID")[attendance_cols].min()
    unavailable = (grouped == 0)
    
    # --- 研究室IDの管理 (削除・マッピングなし) ---
    # 🚨 修正箇所: 削除リストとマッピングを完全に排除
    current_labs_id = sorted([lab_id for lab_id in grouped.index.tolist()])

    # 研究室名一覧ファイルの作成 (全IDを使用)
    lab_map_df = schedule_df[["研究室ID", "研究室"]].drop_duplicates().set_index("研究室ID").sort_index()
    lab_map_df = lab_map_df.reset_index(drop=True)

    # 学生数は schedule_df から取得
    st_count_df = schedule_df[["研究室ID", "参加学生数"]].drop_duplicates().set_index("研究室ID")

    st_count_map = OrderedDict()
    for lab_id, count_series in st_count_df.iterrows():
        # 存在する研究室IDをそのまま使用
        st_count_map[lab_id] = int(count_series.iloc[0])


    # 参加不可セッションの整形 (IDのマッピングなし)
    unavailable = unavailable.stack()
    unavailable = unavailable[unavailable].reset_index()
    unavailable.columns = ["研究室ID", "セッション", "0"]
    unavailable["セッション"] = unavailable["セッション"].astype(str).str[1:].astype(int)

    j_ = list()
    for _, row in unavailable.iterrows():
        lab_id = row['研究室ID']
        # 参加不可の研究室IDはそのまま使用
        j_.append(f"{row['セッション']} {lab_id} 0")


    # データペア作成 (過去の同時発表ペア)
    pair1 = pattern(PREV2_STUDENT, SESSIONS)
    pair2 = pattern(PREV_STUDENT, SESSIONS)

    data_lab_id_str = sorted([p1 for p1 in pair1 if p1 in pair2])

    data = []
    for id1_str, id2_str in data_lab_id_str:
        try:
            lab_id1 = int(id1_str)
            lab_id2 = int(id2_str)
        except ValueError:
            continue

        # 🚨 修正箇所: IDの存在チェックを、現在の有効な研究室IDリストに対して行う
        if lab_id1 in current_labs_id and lab_id2 in current_labs_id:
            data.append(tuple(sorted((lab_id1, lab_id2))))

    data = sorted(list(set(data)))

    # ---------------------------------------------
    # --- データファイルへの書き込み (data.dat) ---
    # ---------------------------------------------
    with open(DATAFILE, "w", encoding="utf-8") as f:
        # D, S_[d] の定義
        num_days = math.ceil(NUM_SESSIONS / 2)
        f.write(f'set D := {" ".join(f"d{i}" for i in range(1, num_days + 1))};\n')

        for day_index in range(1, num_days + 1):
            s_start = (day_index - 1) * 2 + 1
            s_end = day_index * 2

            sessions_for_day = [str(s_start)]
            if s_end <= NUM_SESSIONS:
                sessions_for_day.append(str(s_end))

            f.write(f'set S_[d{day_index}] := {" ".join(sessions_for_day)};\n')

        f.write(f'set S := {" ".join(str(i) for i in range(1, NUM_SESSIONS + 1))};\n')
        f.write(f'set R := {" ".join(ROOM_NUMBERS)};\n')

        # 空のセット
        f.write('set O :=\n;\n')
        f.write('set C :=\n;\n')

        # G: グループ化制約 (旧IDをそのまま使用)
        old_g_pairs = [(2,3), (4,5), (8,11), (9,10), (12,17), (13,14), (15,16)]

        new_g_pairs = []
        for id1, id2 in old_g_pairs:
            # 🚨 修正箇所: IDのマッピングをせず、現在の有効な研究室IDに含まれているかチェックする
            if id1 in current_labs_id and id2 in current_labs_id:
                 new_g_pairs.append(tuple(sorted((id1, id2))))

        f.write('set G :=\n')
        g_content = ',\n'.join(f"({p[0]},{p[1]})" for p in new_g_pairs)
        f.write(g_content)
        f.write('\n;\n')

        f.write('set NP :=\n;\n')

        # param u: 発表枠上限
        f.write('param u :=\n')
        for session_id, limit in enumerate(limits, 1):
            f.write(f"{session_id} {limit}\n")
        f.write(';\n')

        # L: 研究室 ID の設定 (削除/マッピングなし)
        f.write('set L :=\n')
        f.write(' '.join([str(i) for i in current_labs_id]))
        f.write('\n;\n')

        # K: キーペアの設定 (過去の同時発表ペア)
        f.write('set K :=\n')
        for i, d in enumerate(data):
            f.write(f"({d[0]},{d[1]})" +
                    (",\n" if i < len(data) - 1 else ""))
        f.write('\n;\n')

        # A: 各セッションの発表スロット
        slot_str = ' '.join(str(j) for j in SLOT_NUMBERS)
        for i in range(NUM_SESSIONS):
            f.write(f"set A[{i+1}] := {slot_str};\n")

        # I: 学生の個別 ID
        f.write('set I :=\n')
        i_list = []
        for lab_id, count in st_count_map.items():
            for j in range(count):
                # 研究室IDはそのまま使用
                i_list.append(f"{lab_id}-{j + 1}")
        f.write(' '.join(i_list))
        f.write('\n;\n')

        # j_: 参加不可リスト
        f.write('param j_ :=\n' + '\n'.join(j_) + '\n;\n')

        # b: 学生の個別 ID と研究室 ID の対応
        f.write('param b :=\n')
        b_list = []
        for lab_id, count in st_count_map.items():
            for j in range(count):
                student_id = f"{lab_id}-{j + 1}"
                # 研究室IDはそのまま使用
                b_list.append(f"{lab_id} {student_id} 1")
        f.write('\n'.join(b_list))
        f.write('\n;\n')

        f.write('end;\n')


if __name__ == "__main__":
    main()