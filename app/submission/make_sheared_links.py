import csv
import os
import configparser
import dropbox
from dropbox.exceptions import ApiError
from dropbox import Dropbox 
from pathlib import Path

# ==============================
# 定数定義
# ==============================
# make_file_request.pyで初期配置したファイル名と同じにする
SHARED_FILENAME = "sample.pdf"

# ==============================
# 設定ファイルからパスを取得
# ==============================

config = configparser.ConfigParser()
CURRENT_DIR = Path(__file__).parent
CONFIG_PATH = CURRENT_DIR.joinpath("../../config/config.ini") 
config.read(CONFIG_PATH, encoding="utf-8")

try:
    BASE_PATH = Path(config['path']['schedule_system_all'])
except KeyError:
    print("Error: 'schedule_system_all' key not found in the '[path]' section of config.ini.")
    exit()

try:
    APP_KEY = config['dropbox']['app_key']
    APP_SECRET = config['dropbox']['app_secret']
    REFRESH_TOKEN = config['dropbox']['refresh_token']
except KeyError as e:
    print(f"Error: '{e.args[0]}' key not found in the '[dropbox]' section of config.ini.")
    exit()

# --- Dropboxクライアントの初期化 ---
try:
    dbx = Dropbox(
        app_key=APP_KEY,
        app_secret=APP_SECRET,
        oauth2_refresh_token=REFRESH_TOKEN
    )
    dbx.users_get_current_account()
    print("Dropboxクライアントの初期化に成功しました。")
except Exception as e:
    print(f"Dropboxクライアントの初期化失敗、または認証エラー: {e}")
    exit()

# ==============================
# 最新ファイル取得関数
# ==============================

def get_latest_file_path(folder_path: str) -> str | None:
    """指定フォルダ内の最新更新ファイルパスを返す"""
    try:
        result = dbx.files_list_folder(folder_path)
        latest_file = None
        latest_time = None

        for entry in result.entries:
            if isinstance(entry, dropbox.files.FileMetadata):
                if latest_time is None or entry.server_modified > latest_time:
                    latest_file = entry
                    latest_time = entry.server_modified

        return latest_file.path_lower if latest_file else None
    except ApiError as e:
        print(f"❌ フォルダ取得失敗: {folder_path} - {e}")
        return None

# ==============================
# 削除関数
# ==============================

def delete_file(path: str):
    """Dropbox上のファイルを削除する"""
    try:
        dbx.files_delete_v2(path)
        print(f"🗑️ 削除成功: {path}")
    except ApiError as e:
        if e.error.is_path() and e.error.get_path().is_not_found():
            pass 
        else:
            print(f"❌ ファイル削除失敗: {path} - {e}")

# ==============================
# ファイルコピー（上書き）＆クリーンアップ
# ==============================

def copy_file_and_clean_folder(src_path: str, dest_folder: str, shared_filename: str) -> str | None:
    """
    提出ファイル(src_path)を共有先フォルダ(dest_folder)内のshared_filenameとして上書きコピーし、
    コピーが成功したら、dest_folderにある他のPDFを全て削除する。
    """
    
    dest_path = str(Path(dest_folder).joinpath(shared_filename))
    
    # 1. ソースファイルのメタデータ取得
    try:
        src_metadata = dbx.files_get_metadata(src_path)
    except ApiError:
        print(f"❌ コピー失敗: ソースファイルが見つかりません: {src_path}")
        return None
    
    # 2. 共有先にファイルが存在するかチェックし、ハッシュを比較 (スキップ判定)
    is_copied = False
    try:
        dest_metadata = dbx.files_get_metadata(dest_path)
        if src_metadata.content_hash == dest_metadata.content_hash:
            print(f"ℹ️ スキップ（同一内容）: {src_path}")
            is_copied = False
        else:
            raise ApiError(dropbox.files.DeleteError.path(dropbox.files.DeletePathError.not_found), None) # 強制的に上書きロジックへ
    except ApiError as e:
        # dest_path が見つからない、または内容が異なる場合、上書きを実行
        if e.error.is_path() and e.error.get_path().is_not_found() or not is_copied:
            print(f"🔄 上書きコピー開始: {src_path} → {dest_path}")
            _, res = dbx.files_download(src_path)
            file_data = res.content
            
            # APIで上書きアップロード
            dbx.files_upload(
                file_data, 
                dest_path, 
                mode=dropbox.files.WriteMode.overwrite, # ← URL維持の鍵
                client_modified=src_metadata.client_modified,
                autorename=False
            )
            print(f"✅ 上書き成功: {dest_path}")
            is_copied = True
        else:
            print(f"❌ コピー/アップロード失敗: {src_path} → {dest_path} - {e}")
            return None
    except Exception as e:
        print(f"❌ 予期せぬエラー: {e}")
        return None

    # 3. コピーされたファイル以外のPDFを削除 (クリーンアップ)
    try:
        result = dbx.files_list_folder(dest_folder)
        for entry in result.entries:
            # PDFファイルであり、かつ、今上書きしたファイルではない場合 (ファイル名で比較)
            if (isinstance(entry, dropbox.files.FileMetadata) and 
                entry.name.lower().endswith(".pdf") and 
                entry.name.lower() != shared_filename.lower()):
                
                delete_file(entry.path_lower)

    except ApiError as e:
        print(f"❌ クリーンアップ処理失敗: {dest_folder} - {e}")
        
    return dest_path

# ==============================
# 共有リンク取得（既存のフォルダリンクを利用）
# ==============================

def get_or_create_shared_link(path: str) -> str:
    """既存の共有リンクがあれば取得、なければ作成する (フォルダリンク用)"""
    try:
        # フォルダパスに対してリンクをリスト/作成
        links = dbx.sharing_list_shared_links(path=path, direct_only=True).links
        if links:
            return links[0].url
        
        shared_link_metadata = dbx.sharing_create_shared_link_with_settings(path)
        return shared_link_metadata.url
    except ApiError as e:
        if e.error.is_shared_link_already_exists():
            links = dbx.sharing_get_shared_links(path).links
            if links:
                return links[0].url
        
        print(f"❌ 共有リンク取得/作成失敗: {path} - {e}")
        return ""

# ==============================
# CSVの読み込みと更新
# ==============================

DROPBOX_LINKS_PATH = BASE_PATH.joinpath("data_sheets/processed/dropbox_links.csv")
updated_rows = []

try:
    with open(DROPBOX_LINKS_PATH, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        fieldnames = reader.fieldnames
        if not fieldnames or "学籍番号" not in fieldnames:
             raise ValueError("CSVファイルに '学籍番号' カラムが見つかりません。")

        for row in reader:
            student_id = row["学籍番号"]
            print(f"\n--- {student_id} の処理を開始 ---")

            BASE_DROPBOX_FOLDER = "/"
            abstract_src_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath("submit/abst", student_id))
            thesis_src_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath("submit/full-text", student_id))

            abstract_dest_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath("shear/abst", student_id))
            thesis_dest_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath("shear/full-text", student_id))

            # 1. 最新ファイル取得 (提出フォルダから)
            latest_abstract_file = get_latest_file_path(abstract_src_folder)
            latest_thesis_file = get_latest_file_path(thesis_src_folder)

            # 2. アブストのコピーとクリーンアップ
            if latest_abstract_file:
                # コピー -> クリーンアップを実行
                copied_path = copy_file_and_clean_folder(latest_abstract_file, abstract_dest_folder, SHARED_FILENAME)
                
                # リンクはフォルダに対して発行されているため、ここではリンクを更新しない
                # (リンクは make_file_request.py が担当)
                if copied_path:
                    # 念のためフォルダリンクが失われていないかチェック
                    row["卒論アブスト共有リンク"] = get_or_create_shared_link(abstract_dest_folder)
            else:
                 print(f"⚠️ {student_id} アブスト提出フォルダにファイルが見つかりません。スキップします。")

            # 3. 本文のコピーとクリーンアップ
            if latest_thesis_file:
                copied_path = copy_file_and_clean_folder(latest_thesis_file, thesis_dest_folder, SHARED_FILENAME)
                
                if copied_path:
                    # 念のためフォルダリンクが失われていないかチェック
                    row["卒論本文共有リンク"] = get_or_create_shared_link(thesis_dest_folder)
            else:
                 print(f"⚠️ {student_id} 本文提出フォルダにファイルが見つかりません。スキップします。")

            updated_rows.append(row)

except FileNotFoundError:
    print(f"\n❌ CSVファイルが見つかりません: {DROPBOX_LINKS_PATH}")
    exit()
except Exception as e:
    print(f"\n❌ CSV読み込み中にエラーが発生しました: {e}")
    exit()

# ==============================
# CSVの保存
# ==============================

try:
    with open(DROPBOX_LINKS_PATH, "w", newline='', encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(updated_rows)

    print("\n🎉 最新ファイルのコピー（上書き）とクリーンアップ、共有リンクの更新が完了しました。")
    print(f"処理済みCSV: {DROPBOX_LINKS_PATH}")
except Exception as e:
    print(f"\n❌ CSVファイルへの書き込みに失敗しました: {e}")