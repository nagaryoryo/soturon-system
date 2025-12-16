# /home/comlab/soturon-system/app/ui/models/submission_controller.py

import configparser
import os
import csv
from collections import defaultdict
from io import StringIO 

# ハッシュ計算関数はverifierからインポート
from ui.models import verifier 

# 設定ファイルのパス (config.ini)
CONFIG_FILE_PATH = '/home/comlab/soturon-system/config/config.ini'

# 設定を読み込み、ハッシュ値を取得
config = configparser.ConfigParser()
config.read(CONFIG_FILE_PATH)

try:
    EMPTY_FILE_HASH = config['submission']['empty_file_hash']
except KeyError:
    print("Warning: EMPTY_FILE_HASH not found in config.ini. Using default value.")
    EMPTY_FILE_HASH = "69736c567840131154562c5e5330a59e" 


# ローカルDropboxクライアントのルートパス定義
DROPBOX_ROOT_DIR = "/home/comlab/Dropbox/Apps/abstsystem/shear"


def get_local_file_path(student_id, file_type):
    """
    学籍番号とファイルタイプに基づき、ローカルのPDFファイルパスを構築する。
    """
    if file_type == 'abstract':
        base_dir = os.path.join(DROPBOX_ROOT_DIR, 'abst')
    elif file_type == 'thesis':
        base_dir = os.path.join(DROPBOX_ROOT_DIR, 'full-text')
    else:
        return None

    filename = f"{student_id}.pdf"
    full_path = os.path.join(base_dir, student_id, filename)
    return full_path


def get_submission_status(student_id, file_type):
    """
    ローカルのDropboxフォルダ内のPDFファイルのハッシュ値と提出状態を判定する。
    
    Note: この関数はローカルパスベースであり、教員ページでは from_models を使用することを推奨します。
    """
    file_path = get_local_file_path(student_id, file_type)
    
    if not file_path or not os.path.exists(file_path):
        return {
            'is_submitted': False,
            'filename': 'N/A',
            'hash': EMPTY_FILE_HASH 
        }

    try:
        with open(file_path, 'rb') as f:
            file_data = f.read()
        
        current_hash = verifier.calculate_hash(file_data)
        
        is_submitted = (current_hash != EMPTY_FILE_HASH)
        
        return {
            'is_submitted': is_submitted,
            'filename': os.path.basename(file_path),
            'hash': current_hash
        }
    
    except Exception as e:
        print(f"Error reading local file {file_path}: {e}")
        return {
            'is_submitted': False,
            'filename': os.path.basename(file_path),
            'hash': 'ERROR'
        }


# =======================================================
# 承認済み CSV の読み書きロジック
# =======================================================

def load_approved_status(csv_path, all_student_ids):
    """
    CSVファイル (sheet2.csv) から承認状態を読み込み、メモリ上の辞書を初期化する。
    """
    # 全ての学生IDをFalseで初期化
    approved_status = {sid: {'abstract': False, 'thesis': False} for sid in all_student_ids}
    
    if not os.path.exists(csv_path):
        return approved_status
        
    try:
        # 既存のCSVから、学籍番号と承認状態を読み込む（研究室ID/名は無視）
        with open(csv_path, newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header and header[:3] == ['研究室ID', '研究室名', '学籍番号']:
                for row in reader:
                    if len(row) >= 5: # [研究室ID, 研究室名, 学籍番号, Abstract承認(Y/N), Thesis承認(Y/N)]
                        student_id = row[2]
                        if student_id in approved_status:
                            approved_status[student_id]['abstract'] = (row[3] == 'Y')
                            approved_status[student_id]['thesis'] = (row[4] == 'Y')
                            
    except Exception as e:
        print(f"Error loading approved status from CSV: {e}")

    return approved_status


def update_approved_csv(csv_path, student_id_hint, lab_id_hint, lab_name_hint, approved_data):
    """
    全体の承認状態データに基づき、CSVファイルを完全に書き換えて更新する。
    """
    
    # CSVのディレクトリが存在しない場合は作成
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    
    # ヘッダー定義
    fieldnames = ['研究室ID', '研究室名', '学籍番号', 'Abstract承認', 'Thesis承認']
    
    # 既存のCSVレコードを読み込み、研究室ID/名を保持する（app.pyが落ちても情報を失わないため）
    existing_records = {}
    if os.path.exists(csv_path):
         try:
            with open(csv_path, newline='', encoding='utf-8') as f:
                # DictReaderはヘッダーを自動で処理する
                reader = csv.DictReader(f)
                for row in reader:
                    # ヘッダーチェックを厳密に行う
                    if all(fn in row for fn in fieldnames):
                        existing_records[row['学籍番号']] = row
         except Exception as e:
            print(f"Error reading existing CSV for update: {e}")


    records_to_write = []
    
    for sid, status in approved_data.items():
        # AbstractまたはThesisのどちらかが承認されているレコードのみを書き出す
        if status.get('abstract') or status.get('thesis'):
            
            # 既存レコードが存在する場合、研究室情報を再利用
            if sid in existing_records:
                lab_info = existing_records[sid]
            # 今回操作された学生の場合、最新のヒントを使用
            elif sid == student_id_hint:
                lab_info = {'研究室ID': str(lab_id_hint), '研究室名': lab_name_hint}
            # それ以外は、研究室情報が不明
            else:
                lab_info = {'研究室ID': 'N/A', '研究室名': 'N/A'}
                
            
            records_to_write.append({
                '研究室ID': lab_info['研究室ID'],
                '研究室名': lab_info['研究室名'],
                '学籍番号': sid,
                'Abstract承認': 'Y' if status['abstract'] else 'N',
                'Thesis承認': 'Y' if status['thesis'] else 'N'
            })


    try:
        # CSVファイルを書き込みモードで開く
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            
            writer.writeheader()
            
            # 再構築されたユニークな承認済みリストを書き出し
            for record in records_to_write:
                 writer.writerow(record)
                 
        return True
        
    except Exception as e:
        print(f"Error writing approved status to CSV: {e}")
        return False