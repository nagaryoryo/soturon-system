import time
import logging
import configparser
import dropbox
from dropbox.exceptions import ApiError
from dropbox import Dropbox 
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# ロギング設定
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')

# ==============================
# 定数定義
# ==============================
# ⚠️ 修正: このFIXED_SHARED_FILENAMEは共有リンク維持のために使用されていましたが、
# ご要望に基づき、アップロードファイル名としては使用しません。
# ただし、他のファイルと区別するためにロジック内で使用する可能性を考慮し、ここではコメントアウトまたは保持します。
# FIXED_SHARED_FILENAME = "sample.pdf" 
WATCH_ROOT_LOCAL = Path("/home/comlab/Dropbox/Apps/abstsystem")
BASE_DROPBOX_FOLDER = "/" 

# ==============================
# 設定ファイルとDropboxクライアントのロード
# ==============================

config = configparser.ConfigParser()
CURRENT_DIR = Path(__file__).parent
CONFIG_PATH = CURRENT_DIR.joinpath("../../config/config.ini") 

try:
    config.read(CONFIG_PATH, encoding="utf-8")
    
    APP_KEY = config['dropbox']['app_key']
    APP_SECRET = config['dropbox']['app_secret']
    REFRESH_TOKEN = config['dropbox']['refresh_token']
    
    dbx = Dropbox(
        app_key=APP_KEY,
        app_secret=APP_SECRET,
        oauth2_refresh_token=REFRESH_TOKEN
    )
    dbx.users_get_current_account()
    logging.info("Dropboxクライアントの初期化に成功しました。")
except Exception as e:
    logging.error(f"❌ Dropboxクライアントの初期化失敗、または認証エラー: {e}")
    exit()

# ==============================
# ヘルパー関数
# ==============================

def delete_file(path: str):
    """Dropbox上のファイルを削除する (API使用)"""
    try:
        dbx.files_delete_v2(path)
        logging.info(f"🗑️ 削除成功 (API): {path}")
    except ApiError as e:
        if e.error.is_path() and e.error.get_path().is_not_found():
            pass 
        else:
            logging.error(f"❌ ファイル削除失敗: {path} - {e}")

# ==============================
# ファイルコピー＆クリーンアップロジック (API使用)
# ==============================

def copy_and_clean_shared_folder(local_src_path: Path):
    """ローカル提出ファイルを共有フォルダ内の学籍番号ファイル名に上書きし、他のファイルを削除する"""
    
    try:
        relative_path = local_src_path.relative_to(WATCH_ROOT_LOCAL)
    except ValueError:
        logging.warning(f"File outside watch root: {local_src_path}")
        return

    parts = relative_path.parts # (submit, abst, 都17-0005, test.pdf)
    
    if len(parts) < 4 or parts[0] != "submit" or parts[1] not in ("abst", "full-text"):
        logging.warning(f"Skipping non-submission path: {relative_path}")
        return

    student_id = parts[2]
    content_type = parts[1] 

    # 1. 共有先の固定ファイルパスを定義
    # 📝 修正: アップロードするファイル名を動的に {student_id}.pdf に変更
    upload_filename = f"{student_id}.pdf"
    
    dest_path_api_file = str(Path(BASE_DROPBOX_FOLDER).joinpath(
        "shear", content_type, student_id, upload_filename
    ))
    dest_path_api_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath("shear", content_type, student_id))
    
    logging.info(f"Detected submission for {student_id}. Target file: {dest_path_api_file}")
    
    try:
        # 2-1. ファイルの存在チェック
        if not local_src_path.exists():
            logging.warning(f"⚠️ ファイルが見つかりません。スキップします: {local_src_path}")
            return
            
        # 2-2. ファイルの内容を読み込み
        with local_src_path.open("rb") as f:
            file_data = f.read()

        # 3. 共有フォルダへ上書きアップロード (APIを使用)
        dbx.files_upload(
            file_data, 
            dest_path_api_file, 
            mode=dropbox.files.WriteMode.overwrite, # URL維持の鍵
            autorename=False
        )
        # ログメッセージを修正
        logging.info(f"✅ 上書きアップロード成功 ({upload_filename}): {dest_path_api_file}")

        # 4. コピーされたファイル以外の全PDFを削除 (クリーンアップ)
        cursor = None
        while True:
            if cursor:
                result = dbx.files_list_folder_continue(cursor)
            else:
                result = dbx.files_list_folder(dest_path_api_folder)
                
            for entry in result.entries:
                # PDFファイルであり、かつ、今上書きしたファイルではない場合
                # 📝 修正: 削除対象ファイル名の比較を {student_id}.pdf に変更
                if (isinstance(entry, dropbox.files.FileMetadata) and 
                    entry.name.lower().endswith(".pdf") and 
                    entry.name.lower() != upload_filename.lower()): # <- 比較対象を修正
                    
                    delete_file(entry.path_lower)
            
            if not result.has_more:
                break
            cursor = result.cursor
            
        logging.info(f"🧹 {student_id} の共有フォルダのクリーンアップ完了。")

    except ApiError as e:
        logging.error(f"❌ Dropbox API処理失敗 ({dest_path_api_file}): {e}")
    except Exception as e:
        logging.error(f"❌ 予期せぬエラーが発生 ({local_src_path}): {e}")


# ==============================
# Watchdogイベントハンドラ
# ==============================

class SubmissionHandler(FileSystemEventHandler):
    
    def handle_pdf_event(self, event):
        """on_createdとon_modifiedで共通の処理を行うヘルパーメソッド"""
        # ディレクトリではなく、PDFファイルであること
        if not event.is_directory and event.src_path.lower().endswith('.pdf'):
            logging.info(f"処理を開始: {event.src_path}")
            time.sleep(3) # ファイルの書き込み完了待ち。これは残しておくべき。
            copy_and_clean_shared_folder(Path(event.src_path))
            
    def on_created(self, event):
        """ファイル作成時 (新規提出時) にトリガー"""
        self.handle_pdf_event(event)

    def on_modified(self, event):
        """ファイル変更時 (上書き更新時) にトリガー"""
        # 注意: ディレクトリの変更イベントは無視する (ファイルの変更のみを対象とする)
        if not event.is_directory:
            self.handle_pdf_event(event)


# ==============================
# メイン実行ブロック
# ==============================

if __name__ == "__main__":
    
    event_handler = SubmissionHandler()
    observer = Observer()
    
    watch_path = WATCH_ROOT_LOCAL.joinpath("submit")
    
    if not watch_path.exists():
        logging.error(f"❌ ローカル監視パスが見つかりません: {watch_path}")
        exit()
        
    observer.schedule(event_handler, str(watch_path), recursive=True)
    observer.start()
    
    logging.info(f"✅ ローカル提出フォルダの監視を開始しました: {watch_path}")
    # ログメッセージを修正
    logging.info(f"共有フォルダには 学籍番号.pdf の形式でファイルが上書きアップロードされます。")
    logging.info("Ctrl+Cで終了してください。")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logging.info("監視プロセスを停止します...")
        observer.stop()
    observer.join()