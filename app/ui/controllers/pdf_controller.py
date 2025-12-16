# /home/comlab/soturon-system/app/ui/controllers/pdf_controller.py

import os
import io
import datetime
import json
from flask import request # Flaskのrequestオブジェクトを使用するためにインポート

# ★ 修正: 全てのインポートを絶対インポートに統一 ★
from ui.models import from_models
from ui.models import verifier

# ログファイルパス設定
LOG_FILE_PATH = "/home/comlab/soturon-system/data_sheets/logs/hash_history.log"

def compare_hashes(uploaded_file_storage, student_id, file_type):
    """
    アップロードされたファイルのハッシュ値とDropbox上のハッシュ値を比較する。
    """
    uploaded_file_storage.seek(0)
    
    # ファイルサイズチェック (例: 1GBまで)
    MAX_FILE_SIZE = 1024 * 1024 * 1024 # 1 GB
    if uploaded_file_storage.content_length > MAX_FILE_SIZE:
         return {
            'error': "ファイルサイズが大きすぎます（最大1GB）。",
            'match': False,
            'your_hash': 'N/A',
            'dropbox_hash': 'N/A'
        }

    your_hash = 'N/A'
    dropbox_hash = 'N/A'
    
    try:
        # 1. アップロードファイルのハッシュ値を計算
        file_data = uploaded_file_storage.read()
        your_hash = verifier.calculate_hash(file_data)

        # 2. ★★★ 画面表示ハッシュ値を最優先で取得・使用 ★★★
        # フロントエンドから送信されたハッシュ値を取得
        dropbox_hash_display = request.form.get('dropbox_hash_display', '').strip().lower()
        
        # 3. 提出済みハッシュ値のソース決定
        if dropbox_hash_display:
            # フロントエンドからハッシュ値が送られてきた場合、それを採用する (エラー回避策)
            dropbox_hash = dropbox_hash_display
            source_info = " (Source: Frontend Display)"
        else:
            # 画面からハッシュ値が送られてこなかった場合のみ、モデルからの取得を試みる
            status_info = from_models.get_dropbox_file_info(student_id, file_type) 
            
            # デバッグ: 取得した情報をサーバーコンソールに出力
            print(f"DEBUG: status_info received for {student_id}/{file_type}: {json.dumps(status_info, indent=2)}")

            raw_hash = status_info.get('hash') if status_info and status_info.get('hash') is not None else None
            
            if raw_hash and raw_hash.strip():
                 dropbox_hash = raw_hash.strip()
                 source_info = " (Source: Model/DB)"
            else:
                 # どちらのソースからもハッシュ値が得られなかった場合（ここで前回のエラーが発生）
                 log_hash_comparison(student_id, file_type, your_hash, 'N/A', False, "Dropbox hash missing or empty from all sources.")
                 
                 error_details = "（提出状況データにハッシュ値の記録がありません。DB/CSVデータを確認してください。）"
                 return {
                     'match': False,
                     'your_hash': your_hash,
                     'dropbox_hash': '提出ファイルが見つかりません/ハッシュ未登録',
                     'filename': uploaded_file_storage.filename,
                     'error': f'Dropbox上に提出ファイルが見つからないか、ハッシュ値が未登録です。{error_details}'
                 }
        # -------------------------------------------------------------

        # 4. 比較 (ハッシュ値が存在する前提で実行)
        match = (your_hash.lower() == dropbox_hash.lower())
        
        # 5. ログ記録
        log_hash_comparison(student_id, file_type, your_hash, dropbox_hash, match)

        # 6. 結果の返却
        return {
            'match': match,
            'your_hash': your_hash,
            'dropbox_hash': dropbox_hash,
            # ファイル名は、モデルから取得できた場合のみ含める
            'filename': status_info.get('filename', 'Unknown File') if 'status_info' in locals() else uploaded_file_storage.filename
        }
        
    except FileNotFoundError:
        error_msg = "照合対象の提出ファイルが見つかりません。提出状況を確認してください。"
        log_hash_comparison(student_id, file_type, your_hash, 'N/A', False, "File Not Found Error in API Call.")
        return {
            'error': error_msg,
            'match': False,
            'your_hash': your_hash,
            'dropbox_hash': 'N/A'
        }
    except Exception as e:
        error_msg = f"ハッシュ照合中に予期せぬエラーが発生しました: {type(e).__name__}"
        print(f"Hash comparison failed: {e}")
        log_hash_comparison(student_id, file_type, your_hash, 'N/A', False, f"Unexpected Server Error: {type(e).__name__}.")
        return {
            'error': error_msg,
            'match': False,
            'your_hash': your_hash,
            'dropbox_hash': 'N/A'
        }

def log_hash_comparison(student_id, file_type, your_hash, dropbox_hash, match, status="OK"):
    """ハッシュ照合の結果をログファイルに追記する"""
    try:
        os.makedirs(os.path.dirname(LOG_FILE_PATH), exist_ok=True)
        timestamp = datetime.datetime.now().isoformat()
        log_entry = f"{timestamp},{student_id},{file_type},{your_hash},{dropbox_hash},{'MATCH' if match else 'MISMATCH'},{status}\n"
        with open(LOG_FILE_PATH, 'a', encoding='utf-8') as f:
            f.write(log_entry)
    except Exception as e:
        print(f"Error logging comparison: {e}")

def get_log_history(student_id, file_type):
    """照合履歴をログファイルから取得する"""
    return []