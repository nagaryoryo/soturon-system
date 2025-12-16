# /home/comlab/soturon-system/app/ui/models/from_models.py

import hashlib
import pandas as pd
import requests
import os
import configparser
import dropbox
import io
from dropbox import Dropbox 
from dropbox.exceptions import ApiError


# 設定ファイルのパス
CONFIG_FILE_PATH = '/home/comlab/soturon-system/config/config.ini'

# 設定ファイルを読み込み、認証情報を取得
config = configparser.ConfigParser()
config.read(CONFIG_FILE_PATH)
try:
    APP_KEY = config['dropbox']['app_key']
    APP_SECRET = config['dropbox']['app_secret']
    REFRESH_TOKEN = config['dropbox']['refresh_token']
except KeyError:
    # 認証情報が見つからない場合はKeyErrorで失敗させる
    # 実行環境に応じて設定ファイルを調整してください。
    raise KeyError("Error: Dropbox App Key, App Secret, or Refresh Token not found in config.ini")

# Dropboxクライアントを初期化 (リフレッシュトークンを使用)
dbx = Dropbox(
    app_key=APP_KEY,
    app_secret=APP_SECRET,
    oauth2_refresh_token=REFRESH_TOKEN
)

def get_dropbox_file_info(student_id, file_type):
    """
    Dropbox APIを使用して、指定された学生のフォルダから最新のPDFファイルの
    ハッシュ値とファイル名を取得する。
    
    返り値: 
    - 成功時: {'filename': str, 'hash': str}
    - 失敗時: None (ファイルが見つからない、APIエラーなど)
    """
    if file_type == 'thesis':
        # ★ 重要: Dropbox上の正確なパスを確認してください ★
        dropbox_folder_path = f'/共有/本文/{student_id}'
    elif file_type == 'abstract':
        # ★ 重要: Dropbox上の正確なパスを確認してください ★
        dropbox_folder_path = f'/共有/アブスト/{student_id}'
    else:
        print(f"Error: Invalid file type '{file_type}'")
        return None

    try:
        # フォルダの中身をリストアップし、最新のPDFファイルを探す
        result = dbx.files_list_folder(path=dropbox_folder_path)
        latest_pdf_file = None
        latest_time = None

        for entry in result.entries:
            # FileMetadataか確認し、かつファイル名が.pdfで終わるか確認
            if isinstance(entry, dropbox.files.FileMetadata) and entry.name.lower().endswith('.pdf'):
                # サーバー修正日時 (server_modified) を比較して最新ファイルを選ぶ
                if latest_time is None or entry.server_modified > latest_time:
                    latest_pdf_file = entry
                    latest_time = entry.server_modified
        
        if not latest_pdf_file:
            # ファイルが見つからなかった場合、ここでNoneを返す
            return None

        # 最新ファイルのパスを使用
        dropbox_file_path = latest_pdf_file.path_lower 
        
        # API経由でファイルをダウンロード
        md, res = dbx.files_download(path=dropbox_file_path)
        
        # ダウンロードしたバイナリデータからハッシュ値を計算 (MD5)
        hasher = hashlib.md5()
        hasher.update(res.content)
        calculated_hash = hasher.hexdigest()
        
        # ハッシュ値とファイル名を辞書として返す
        return {
            'filename': latest_pdf_file.name,
            'hash': calculated_hash
        }
    
    except ApiError as e:
        # フォルダがない、ファイルが見つからないなどの場合、Noneを返す
        if e.error.is_path() and e.error.get_path().is_not_found():
             # 提出ファイルが見つからないのは提出されていないことを意味するため、ログは抑制
             pass 
        else:
            print(f"Dropbox API Error for {student_id} ({file_type}): {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred for {student_id} ({file_type}): {e}")
        return None

def calculate_dropbox_hash(student_id, file_type):
    # ファイル情報を取得し、ハッシュのみを返す
    file_info = get_dropbox_file_info(student_id, file_type)
    if file_info:
        return file_info['hash']
    return None

def calculate_dropbox_filename(student_id, file_type):
    # ファイル情報を取得し、ファイル名のみを返す
    file_info = get_dropbox_file_info(student_id, file_type)
    if file_info:
        return file_info['filename']
    return None