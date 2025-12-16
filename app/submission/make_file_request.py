import csv
import os
import configparser
import dropbox
from dropbox.exceptions import ApiError
from dropbox import Dropbox
from pathlib import Path

# ==============================
# 🗂️ 定数定義
# ==============================
CHUNK_SIZE = 4 * 1024 * 1024
# BASE_PATHと結合するための相対パス
LOCAL_SAMPLE_PDF_PATH = Path("data_sheets/raw/sample.pdf") 
BASE_DROPBOX_FOLDER = "/"

# 既存のトップレベルフォルダの定義
EXISTING_FOLDER_STRUCTURE = [
    "submit/abst",
    "submit/full-text",
    "shear/abst",
    "shear/full-text"
]

# 研究室ごとのベースフォルダ定義
LAB_BASE_FOLDERS = {
    "abst": "abust-books/lab-group/abst",
    "full-text": "abust-books/lab-group/full-text"
}

# セッションごとのベースフォルダ定義
SESSION_BASE_FOLDERS = {
    "abst": "abust-books/session-group/abst",
    "full-text": "abust-books/session-group/full-text"
}

# 全体公開用フォルダの定義
ALL_GROUP_FOLDERS = [
    "abust-books/all/abst",
    "abust-books/all/full-text"
]

# ==============================
# ⚙️ 設定ファイルとパスの初期設定
# ==============================

config = configparser.ConfigParser()
CURRENT_DIR = Path(__file__).parent
CONFIG_PATH = CURRENT_DIR.joinpath("../../config/config.ini") 

# 設定ファイルの読み込み
try:
    config.read(CONFIG_PATH, encoding="utf-8")
except Exception as e:
    print(f"Error reading config file at {CONFIG_PATH}: {e}")
    exit()

# 基本パスの取得
try:
    BASE_PATH = Path(config['path']['schedule_system_all'])
except KeyError:
    print("Error: 'schedule_system_all' key not found in the '[path]' section of config.ini.")
    exit()

# Dropbox認証情報の取得
try:
    APP_KEY = config['dropbox']['app_key']
    APP_SECRET = config['dropbox']['app_secret']
    REFRESH_TOKEN = config['dropbox']['refresh_token']
except KeyError as e:
    print(f"Error: '{e.args[0]}' key not found in the '[dropbox]' section of config.ini. Please check if APP_KEY, APP_SECRET, and REFRESH_TOKEN are set.")
    exit()

# データファイルパスの定義
S_MAIL_LIST_PATH = BASE_PATH.joinpath("data_sheets/raw/S_mail_list.csv")
M_MAIL_LIST_PATH = BASE_PATH.joinpath("data_sheets/raw/M_mail_list.csv")
LAB_NAME_CSV_PATH = BASE_PATH.joinpath("data_sheets/raw/lab_name.csv")
SESSION_CSV_PATH = BASE_PATH.joinpath("data_sheets/processed/sheet/sheet1.csv")
DROPBOX_LINKS_PATH = BASE_PATH.joinpath("data_sheets/processed/dropbox_links.csv")
ALL_URL_PATH = BASE_PATH.joinpath("data_sheets/processed/all_url.csv")
LAB_URL_PATH = BASE_PATH.joinpath("data_sheets/processed/lab_url.csv")
SESSION_URL_PATH = BASE_PATH.joinpath("data_sheets/processed/session_url.csv")

# ==============================
# ☁️ Dropboxクライアントの初期化
# ==============================

try:
    dbx = Dropbox(
        app_key=APP_KEY,
        app_secret=APP_SECRET,
        oauth2_refresh_token=REFRESH_TOKEN
    )
    dbx.users_get_current_account()
    print("====================================")
    print("Dropboxクライアントの初期化に成功しました。")
    print("====================================")
except Exception as e:
    print(f"Dropboxクライアントの初期化失敗、または認証エラー: {e}")
    exit()


# ==============================
# 🛠️ データ読み込みヘルパー関数
# ==============================

def read_student_ids(file_path: Path):
    """CSVファイルから学籍番号を読み込む (3列目/インデックス2)"""
    student_ids = []
    try:
        with open(file_path, newline='', encoding='utf-8') as csvfile:
            reader = csv.reader(csvfile)
            for row in reader:
                if len(row) >= 3:
                    # 前後の空白を削除
                    student_ids.append(row[2].strip()) 
        return student_ids
    except FileNotFoundError:
        print(f"Warning: Student list file not found at {file_path}")
        return []
    except Exception as e:
        print(f"Error reading student list file {file_path}: {e}")
        return []

def read_lab_data(file_path: Path):
    """
    CSVファイルから研究室IDと名前を読み込む。
    1列のみの場合は自動的にIDを採番する。
    読み込みエラー時は空リストを返し、処理をスキップする。
    """
    lab_data = []
    try:
        with open(file_path, newline='', encoding='utf-8') as csvfile:
            reader = csv.reader(csvfile)
            for i, row in enumerate(reader):
                # 空行またはコメント行のスキップ (最初の要素が空かチェック)
                if not row or not row[0].strip():
                    continue

                lab_id = ""
                lab_name = ""
                
                if len(row) >= 2:
                    # 2列以上の場合: [ID, 名前] 形式と見なす
                    lab_id = row[0].strip()
                    lab_name = row[1].strip()
                elif len(row) == 1:
                    # 1列の場合: [名前] 形式と見なし、IDを自動採番
                    # 採番は、読み込まれた有効なデータ行の数に合わせて行う
                    lab_id = f"{len(lab_data) + 1:02d}"
                    lab_name = row[0].strip()

                if lab_id and lab_name:
                    lab_data.append({"id": lab_id, "name": lab_name})
        
        if lab_data:
            print(f"✅ 研究室リストの読み込みに成功しました: {file_path}")
            return lab_data
        else:
            print(f"⚠️ Warning: 研究室リストファイルは見つかりましたが、有効なデータ行がありませんでした: {file_path}")
            return []
            
    except FileNotFoundError:
        print(f"❌ Error: 研究室リストファイルが見つかりません: {file_path}。研究室ごとの処理をスキップします。")
        return []
    except Exception as e:
        print(f"❌ Error reading lab list file {file_path}: {e}。研究室ごとの処理をスキップします。")
        return []

def extract_session_data(file_path: Path):
    """CSVファイルからセッションIDと教室名を抽出する。読み込みエラー時は空リストを返し、処理をスキップする。"""
    session_data = []
    
    try:
        with open(file_path, newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            for row in reader:
                # 最初の要素がセッションIDのパターン ('4101-S1'など) で、かつ2列目が「発表会場」を含むことをチェック
                if (row and len(row) >= 2 and len(row[0].strip()) > 3 and 
                    '-' in row[0] and 'S' in row[0] and '発表会場' in row[1]):
                    session_id = row[0].strip()
                    room_name = row[1].strip()
                    session_data.append({"id": session_id, "name": room_name})
        
        if session_data:
            print(f"✅ セッションリストの読み込みに成功しました: {file_path}")
            return session_data
        else:
            print(f"⚠️ Warning: セッションリストファイルが見つかりましたが、有効なセッション行がありませんでした: {file_path}")
            return []

    except FileNotFoundError:
        print(f"❌ Error: セッションリストファイルが見つかりません: {file_path}。セッションごとの処理をスキップします。")
        return []
    except Exception as e:
        print(f"❌ Error reading session list file {file_path}: {e}。セッションごとの処理をスキップします。")
        return []

# ==============================
# ☁️ Dropbox操作ヘルパー関数
# ==============================

def create_folder(path: str):
    """Dropbox上にフォルダを作成"""
    try:
        dbx.files_create_folder_v2(path)
    except ApiError as e:
        # ConflictError (既にフォルダが存在する場合) は無視
        if isinstance(e.error, dropbox.files.CreateFolderError) and e.error.get_path().is_conflict():
            pass # フォルダ作成のログは量が多いため抑制
        else:
            print(f"❌ フォルダ作成失敗: {path} - {e}")

# 修正点1: 引数名をstudent_idからfile_prefixに変更し、ファイル名に使用
def upload_sample_pdf(local_path: Path, dropbox_dest_path: str, file_prefix: str):
    """ローカルのPDFをDropboxにアップロードする (file_prefix.pdfを初期配置)"""
    full_local_path = BASE_PATH.joinpath(local_path)
    if not full_local_path.exists():
        print(f"❌ アップロード失敗: ローカルファイルが見つかりません: {full_local_path}")
        return

    # file_size = full_local_path.stat().st_size # 未使用のためコメントアウト
    
    # ファイル名をfile_prefix.pdfとして設定
    file_name = f"{file_prefix}.pdf"
    destination_path = str(Path(dropbox_dest_path).joinpath(file_name))

    try:
        # ファイル全体を一度に読み込んでアップロード
        with full_local_path.open("rb") as f:
            dbx.files_upload(
                f.read(),
                destination_path,
                mode=dropbox.files.WriteMode.overwrite 
            )
        return True
    except ApiError as e:
        print(f"❌ Dropboxアップロード失敗: {destination_path} - {e}")
        return False
    except Exception as e:
        print(f"❌ ファイル読み込み/アップロード中に予期せぬエラーが発生: {e}")
        return False

def create_file_request(title: str, destination: str):
    """
    Dropboxファイルリクエストリンクを作成 (提出リンク)。
    成功時に作成ログを出力し、既に存在する場合は簡潔なメッセージを出力する。
    """
    try:
        request = dbx.file_requests_create(title=title, destination=destination)
        # ログを追加
        print(f"✅ 提出リンク: '{title}' をフォルダ '{destination}' に新規作成しました。")
        return request.url
    except ApiError as e:
        # FileRequestAlreadyExistsError などを検出
        if isinstance(e.error, dropbox.file_requests.CreateFileRequestError) and e.error.is_already_exists():
            # 簡潔なログを出力
            print(f"ℹ️ 提出リンク '{title}' はすでに存在します")
            return ""
        else:
            print(f"❌ ファイルリクエスト作成失敗: {title} - {e}")
            return ""

def create_shared_link(path: str):
    """
    指定されたパスに共有リンクを作成 (既存があれば取得)。
    成功時、または既存リンク取得時に簡潔なログを出力する。
    """
    try:
        # 1. 共有リンクの新規作成を試みる
        shared_link_metadata = dbx.sharing_create_shared_link_with_settings(path)
        # 新規作成成功時のログ
        print(f"✅ 共有リンクを新規作成しました: {path}")
        return shared_link_metadata.url
    except ApiError as e:
        # リンクが既に存在する場合
        if e.error.is_shared_link_already_exists():
            # 既存のリンク情報を取得する
            links = dbx.sharing_get_shared_links(path).links
            if links:
                # 既存リンクのURLを正常に返却し、簡潔なログを出力
                print(f"ℹ️ 共有リンク '{path}' はすでに存在します")
                return links[0].url
            else:
                # 既存リンクの取得自体に失敗した場合のみ、エラーを出力
                print(f"❌ 共有リンク取得失敗（既存リンク取得失敗）: {path} - {e}")
                return ""
        else:
            # その他の共有リンク作成失敗
            print(f"❌ 共有リンク作成失敗: {path} - {e}")
            return ""

# ==============================
# 🚀 メイン処理の実行
# ==============================

# ------------------------------
# 学籍番号の読み込み
# ------------------------------
student_ids = read_student_ids(S_MAIL_LIST_PATH) + read_student_ids(M_MAIL_LIST_PATH)

if not student_ids:
    print("Error: No student IDs found. Exiting.")
    exit()

# ------------------------------
# 1. 学生ごとのリンク生成とCSV保存 (既存処理)
# ------------------------------
print("\n--- 1. 学生ごとの提出/共有フォルダとリンクを処理 ---")

# 既存のトップレベルフォルダの作成
for folder in EXISTING_FOLDER_STRUCTURE:
    create_folder(str(Path(BASE_DROPBOX_FOLDER).joinpath(folder)))

dropbox_links = []
print(f"合計 **{len(student_ids)}** 件の学生IDを処理します...")

for student_id in student_ids:
    # 提出フォルダパスの構築
    abstract_submit_path = Path(BASE_DROPBOX_FOLDER).joinpath("submit/abst", student_id)
    thesis_submit_path = Path(BASE_DROPBOX_FOLDER).joinpath("submit/full-text", student_id)
    abstract_submit_folder = str(abstract_submit_path)
    thesis_submit_folder = str(thesis_submit_path)

    # 提出フォルダの作成
    create_folder(abstract_submit_folder)
    create_folder(thesis_submit_folder)

    # 提出リンクの作成とログ出力
    abstract_submit_link = create_file_request(f"{student_id} アブスト提出", abstract_submit_folder)
    thesis_submit_link = create_file_request(f"{student_id} 本文提出", thesis_submit_folder)

    # 共有フォルダパスの構築
    abstract_shared_path = Path(BASE_DROPBOX_FOLDER).joinpath("shear/abst", student_id)
    thesis_shared_path = Path(BASE_DROPBOX_FOLDER).joinpath("shear/full-text", student_id)
    abstract_shared_folder = str(abstract_shared_path)
    thesis_shared_folder = str(thesis_shared_path)

    # 共有フォルダの作成
    create_folder(abstract_shared_folder)
    create_folder(thesis_shared_folder)

    # 1. 共有フォルダ自体にリンクを生成とログ出力
    abstract_shared_link = create_shared_link(abstract_shared_folder)
    thesis_shared_link = create_shared_link(thesis_shared_folder)

    # 2. 未提出用PDFのアップロードを実行 (初期ファイル配置) - student_idをファイル名に使用
    # ユーザー要望により、アブストフォルダ (abstract_shared_folder) へのアップロードはスキップ
    # upload_sample_pdf(LOCAL_SAMPLE_PDF_PATH, abstract_shared_folder, student_id) 
    # 学生ごとの本文共有フォルダへの初期配置は維持（変更要求なしのため）
    upload_sample_pdf(LOCAL_SAMPLE_PDF_PATH, thesis_shared_folder, student_id)
    
    dropbox_links.append([
        student_id,
        abstract_submit_link,
        thesis_submit_link,
        abstract_shared_link,
        thesis_shared_link
    ])

# CSVファイルへの書き出し
try:
    with open(DROPBOX_LINKS_PATH, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            "学籍番号",
            "Dropboxアブスト提出リンク",
            "Dropbox卒論提出リンク",
            "卒論アブスト共有リンク", # フォルダリンク
            "卒論本文共有リンク"    # フォルダリンク
        ])
        writer.writerows(dropbox_links)
    print(f"\n🎉 1. 学生ごとの提出リンクと共有リンクの生成・保存が完了しました。ファイル: {DROPBOX_LINKS_PATH}")

except Exception as e:
    print(f"\n❌ 1. 学生ごとのCSVファイルへの書き込みに失敗しました: {e}")


# ------------------------------
# 2. 全体公開用フォルダの作成とリンク生成 (新規処理2)
# ------------------------------
print("\n--- 2. 全体公開用フォルダとリンクを処理 ---")

all_links = []
for folder_path in ALL_GROUP_FOLDERS:
    full_path = str(Path(BASE_DROPBOX_FOLDER).joinpath(folder_path))
    
    create_folder(full_path)
    # 共有リンクの作成とログ出力
    shared_link = create_shared_link(full_path)

    folder_type = "アブスト" if "abst" in folder_path else "本文"
    folder_name = folder_path.replace("abust-books/all/", "")

    all_links.append([
        folder_name,
        folder_type,
        shared_link
    ])

# CSVファイルへの書き出し
try:
    with open(ALL_URL_PATH, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            "フォルダ名",
            "ファイル種別",
            "共有リンク"
        ])
        writer.writerows(all_links)
    print(f"🎉 2. 全体公開用フォルダの共有リンクの生成・保存が完了しました。ファイル: {ALL_URL_PATH}")
except Exception as e:
    print(f"❌ 2. 全体公開用CSVファイルへの書き込みに失敗しました: {e}")


# ------------------------------
# 3. Lab Group (研究室ごと) フォルダの作成とリンク生成 (新規処理3)
# ------------------------------
print("\n--- 3. 研究室ごとの共有フォルダとリンクを処理 ---")

# 研究室データの読み込み (エラー時は空リストを返す)
lab_data = read_lab_data(LAB_NAME_CSV_PATH)
lab_links = []

if not lab_data:
    print("ℹ️ 研究室データがないため、研究室ごとのフォルダ作成とリンク生成をスキップします。")
else:
    for item in lab_data:
        lab_id = item["id"]
        lab_name = item["name"]
        
        # フォルダパスの構築
        abst_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath(LAB_BASE_FOLDERS["abst"], lab_name))
        full_text_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath(LAB_BASE_FOLDERS["full-text"], lab_name))
        
        # フォルダ作成
        create_folder(abst_folder)
        create_folder(full_text_folder)
        
        # 共有リンク作成とログ出力
        abst_link = create_shared_link(abst_folder)
        full_text_link = create_shared_link(full_text_folder)

        # サンプルPDFのアップロード (本文フォルダのみ)
        # ユーザーの要望により、研究室ごとのサンプルPDFアップロードを削除
        # upload_sample_pdf(LOCAL_SAMPLE_PDF_PATH, full_text_folder, lab_id) 
        
        lab_links.append([
            lab_id,
            lab_name,
            abst_link,
            full_text_link
        ])

    # CSVファイルへの書き出し
    try:
        with open(LAB_URL_PATH, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow([
                "研究室ID",
                "研究室名",
                "アブストURL",
                "本文URL"
            ])
            writer.writerows(lab_links)
        print(f"🎉 3. 研究室ごとの共有リンクの生成・保存が完了しました。ファイル: {LAB_URL_PATH}")
    except Exception as e:
        print(f"❌ 3. 研究室ごとのCSVファイルへの書き込みに失敗しました: {e}")


# ------------------------------
# 4. Session Group (セッションごと) フォルダの作成とリンク生成 (新規処理4)
# ------------------------------
print("\n--- 4. セッションごとの共有フォルダとリンクを処理 ---")

# セッションデータの読み込み (エラー時は空リストを返す)
session_data = extract_session_data(SESSION_CSV_PATH)
session_links = []

if not session_data:
    print("ℹ️ セッションデータがないため、セッションごとのフォルダ作成とリンク生成をスキップします。")
else:
    for item in session_data:
        session_id = item["id"]
        room_name = item["name"] # 教室名として使用
        
        # フォルダパスの構築 (Dropbox上はセッションIDを使用)
        abst_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath(SESSION_BASE_FOLDERS["abst"], session_id))
        full_text_folder = str(Path(BASE_DROPBOX_FOLDER).joinpath(SESSION_BASE_FOLDERS["full-text"], session_id))
        
        # フォルダ作成
        create_folder(abst_folder)
        create_folder(full_text_folder)
        
        # 共有リンク作成とログ出力
        abst_link = create_shared_link(abst_folder)
        full_text_link = create_shared_link(full_text_folder)

        # サンプルPDFのアップロード (本文フォルダのみ)
        # ユーザーの要望により、セッションごとのサンプルPDFアップロードを削除
        # upload_sample_pdf(LOCAL_SAMPLE_PDF_PATH, full_text_folder, session_id)
        
        session_links.append([
            session_id,
            room_name,
            abst_link,
            full_text_link
        ])

    # CSVファイルへの書き出し
    try:
        with open(SESSION_URL_PATH, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow([
                "セッションID",
                "教室名",
                "アブストリンク",
                "本文リンク"
            ])
            writer.writerows(session_links)
        print(f"🎉 4. セッションごとの共有リンクの生成・保存が完了しました。ファイル: {SESSION_URL_PATH}")
    except Exception as e:
        print(f"❌ 4. セッションごとのCSVファイルへの書き込みに失敗しました: {e}")
    
print("\n====================================")
print("すべてのDropboxフォルダとリンクの処理が完了しました。")
print("====================================")