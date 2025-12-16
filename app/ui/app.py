import sys
import os
import configparser
import csv
from urllib.parse import unquote
import json # JSON処理のために追加

# --- 環境設定とパス設定 ---
# このファイル (.py) の絶対パスを取得
current_file_path = os.path.abspath(__file__)
current_dir = os.path.dirname(current_file_path)

# appディレクトリの親 (app/) をPythonの検索パスに強制追加する
# これにより、複雑なパッケージインポートのエラーを防ぎ、絶対インポートを可能にする。
app_root = os.path.abspath(os.path.join(current_dir, '..'))
if app_root not in sys.path:
    sys.path.insert(0, app_root)
# ----------------------------

from flask import Flask, render_template, request, jsonify, url_for, redirect, abort

# ★ 修正: 絶対インポートに統一 ★
from ui.controllers import submission_controller
from ui.controllers import pdf_controller 
from ui.models import from_models # from_modelsの関数が必要なため追加

# --- CSVファイルパス設定 ---
# これらのパスは config.ini への依存度が高いため、configから取得する前にデフォルトを設定
DROPBOX_LINKS_CSV = "/home/comlab/soturon-system/data_sheets/processed/dropbox_links.csv"
APPROVED_STUDENTS_CSV = "/home/comlab/soturon-system/data_sheets/processed/sheet/sheet2.csv"
# -----------------------------------

# 設定ファイルのパス
CONFIG_FILE_PATH = '/home/comlab/soturon-system/config/config.ini'

# --- グローバルデータキャッシュと設定読み込み ---
LAB_DATA = {
    'names': [],
    'name_to_id': {},
    'students_by_lab_id': {},
    'approved_status': {}, 
    'lab_urls': {},
    'session_urls': [],
    'all_urls': {} # ★ 修正: 全体の概要集URL用のキーを追加
}

# config.iniから設定を読み込み、EMPTY_FILE_HASHを取得
CONFIG = configparser.ConfigParser()
CONFIG.read(CONFIG_FILE_PATH)
EMPTY_FILE_HASH = CONFIG.get('submission', 'EMPTY_FILE_HASH', fallback='2a30aeb4a9558b99bec598f774161a82')

# ★ 修正: パスワード設定の読み込み (config.iniの[UI]セクションから取得) ★
TEACHER_PASSWORD = CONFIG.get('UI', 'Password', fallback='default_password')


def _get_config_path(config, section, key, default=None):
    """config.iniから安全にパスを取得するヘルパー関数"""
    try:
        # パスの重複スラッシュを os.path.join で解消
        return os.path.normpath(config[section][key])
    except KeyError:
        return default

def _load_lab_urls(config):
    """lab_url.csvから研究室ごとの概要集URLをロードする"""
    
    # config.iniにキーがないため、ハードコードされたパス (lab_url.csv) を使用
    lab_url_csv_path = "/home/comlab/soturon-system/data_sheets/processed/lab_url.csv" 
    
    urls = {}
    if os.path.exists(lab_url_csv_path):
        try:
            with open(lab_url_csv_path, newline='', encoding='utf-8') as csvfile:
                reader = csv.DictReader(csvfile)
                for row in reader:
                    lab_name = row.get('研究室名')
                    if lab_name:
                        urls[lab_name.strip()] = {
                            'abstract_url': row.get('アブストURL', ''),
                            'thesis_url': row.get('本文URL', '')
                        }
        except Exception as e:
            print(f"Error loading lab URLs from {lab_url_csv_path}: {e}")
    else:
        print(f"Warning: Lab URL CSV file not found at {lab_url_csv_path}")

    return urls

def _load_session_urls(config):
    """session_url.csvからセッションごとの概要集URLをロードする"""
    
    # config.iniにキーがないため、正しいCSVファイルのパスを直接指定する
    session_url_csv_path = "/home/comlab/soturon-system/data_sheets/processed/session_url.csv"
    
    urls = []
    if os.path.exists(session_url_csv_path):
        try:
            with open(session_url_csv_path, newline='', encoding='utf-8') as csvfile:
                reader = csv.DictReader(csvfile)
                for row in reader:
                    urls.append({
                        # CSVヘッダーに合わせてキー名を修正
                        'session_id': row.get('セッションID', ''),
                        'room_name': row.get('教室名', ''),
                        'abstract_url': row.get('アブストリンク', ''),
                        'thesis_url': row.get('本文リンク', '')
                    })
        except Exception as e:
            print(f"Error loading session URLs from {session_url_csv_path}: {e}")
    else:
        print(f"Warning: Session URL CSV file not found at {session_url_csv_path}")

    return urls

def _load_all_urls():
    """all_url.csvから全体の概要集URLをロードする"""
    
    # ユーザーから提供されたパスを使用
    all_url_csv_path = "/home/comlab/soturon-system/data_sheets/processed/all_url.csv" 
    
    urls = {}
    if os.path.exists(all_url_csv_path):
        try:
            with open(all_url_csv_path, newline='', encoding='utf-8') as csvfile:
                reader = csv.DictReader(csvfile)
                for row in reader:
                    file_type = row.get('ファイル種別')
                    shared_link = row.get('共有リンク')
                    if file_type and shared_link:
                        # ファイル種別（例: アブスト、本文）をキーとしてURLを保存
                        urls[file_type.strip()] = shared_link.strip()
        except Exception as e:
            print(f"Error loading all URLs from {all_url_csv_path}: {e}")
    else:
        print(f"Warning: All URL CSV file not found at {all_url_csv_path}")

    return urls

def _load_all_csv_data():
    """
    config.iniに基づき、研究室名と学生データを全てロードし、LAB_DATAを初期化する。
    """
    global LAB_DATA
    
    # 1. 研究室名リストのロード (lab_name.csv)
    lab_name_csv_path = _get_config_path(CONFIG, 'csv', 'lab_name')
    lab_names = []
    if lab_name_csv_path:
        try:
            with open(lab_name_csv_path, newline='', encoding='utf-8') as csvfile:
                reader = csv.reader(csvfile)
                lab_names = [row[0].strip() for row in reader if row and row[0].strip()]
            
            LAB_DATA['names'] = lab_names
            LAB_DATA['name_to_id'] = {name: i + 1 for i, name in enumerate(lab_names)}
            
            for i in range(1, len(lab_names) + 1):
                LAB_DATA['students_by_lab_id'][i] = []
                
        except Exception as e:
            print(f"Error loading lab names from {lab_name_csv_path}: {e}")
            
    # 2. 学生リストのロード (S_mail_list.csv, M_mail_list.csv)
    student_csv_paths = [
        _get_config_path(CONFIG, 'csv', 'S_list'),
        _get_config_path(CONFIG, 'csv', 'M_list')
    ]
    
    all_student_ids = set()
    for csv_path in student_csv_paths:
        if csv_path:
            try:
                with open(csv_path, newline='', encoding='utf-8') as csvfile:
                    reader = csv.reader(csvfile)
                    for row in reader:
                        if len(row) >= 4:
                            student_id = row[2].strip()
                            student_name = row[1].strip()
                            try:
                                lab_id = int(row[3].strip())
                            except ValueError:
                                # IDが整数でない場合はスキップ (ヘッダー行などが該当)
                                continue 
                            
                            if lab_id in LAB_DATA['students_by_lab_id']:
                                LAB_DATA['students_by_lab_id'][lab_id].append({
                                    'id': student_id,
                                    'name': student_name,
                                    'lab_id': lab_id
                                })
                                all_student_ids.add(student_id)
            except Exception as e:
                print(f"Error loading student list from {csv_path}: {e}")
    
    # 3. 承認済みステータスの初期ロード
    LAB_DATA['approved_status'] = submission_controller.load_approved_status(APPROVED_STUDENTS_CSV, all_student_ids)

    # 4. 概要集URLのロード
    LAB_DATA['lab_urls'] = _load_lab_urls(CONFIG)
    LAB_DATA['session_urls'] = _load_session_urls(CONFIG)
    
    # ★ 修正: 全体概要集URLのロードを追加
    LAB_DATA['all_urls'] = _load_all_urls()


# アプリケーション初期化前にデータをロード
_load_all_csv_data()
# --- グローバルデータキャッシュ終わり ---


# ★ 修正: テンプレートフォルダのパスを確実にする ★
# このファイル (app/ui/app.py など) から見た templates フォルダのパス
template_dir = os.path.join(current_dir, 'views', 'templates')
if not os.path.isdir(template_dir):
    # 'ui' ディレクトリがアプリケーションルートの場合の代替パスを試行
    template_dir = os.path.join(current_dir, 'templates')
    
app = Flask(__name__, template_folder=template_dir)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024 # 最大ファイルサイズを50MBに設定

# ==================================
# ヘルパー関数: CSVから共有リンクを検索
# ==================================
def get_shared_link_from_csv(student_id):
    """
    CSVファイルから指定された学籍番号の共有リンクを取得します。
    
    戻り値: { 'thesis_link': str, 'abstract_link': str } または None
    """
    try:
        # DROPBOX_LINKS_CSVはグローバル変数として定義済み
        with open(DROPBOX_LINKS_CSV, newline='', encoding='utf-8') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                if row.get("学籍番号") == student_id:
                    # デコード処理を追加 (URLエンコードされている可能性があるため)
                    abstract_link = row.get("卒論アブスト共有リンク", "")
                    thesis_link = row.get("卒論本文共有リンク", "")
                    
                    return {
                        'abstract_link': unquote(abstract_link) if abstract_link else "",
                        'thesis_link': unquote(thesis_link) if thesis_link else ""
                    }
        return None
    except FileNotFoundError:
        print(f"Error: CSV file not found at {DROPBOX_LINKS_CSV}")
        return None
    except Exception as e:
        print(f"Error reading CSV: {e}")
        return None

# ==================================
# ルーティング定義
# ==================================

@app.route('/home')
def home():
    """ホームページを表示する (学生種別とIDを入力して遷移するページ)"""
    return render_template('home.html')

# app.py の teacher_home() 関数を修正
@app.route('/teacher_home')
def teacher_home():
    """教員ホームページを表示する (研究室選択画面)"""
    
    # ★ 修正: パスワードチェックの追加 ★
    input_password = request.args.get('password')
    
    # パスワードが設定値と一致しない場合、アクセスを拒否
    if input_password != TEACHER_PASSWORD:
        # 認証失敗を明確に示すため、403 Forbidden（または401 Unauthorized）を返すのが適切
        # 今回は簡易的に403とする
        return "アクセスが拒否されました。正しいパスワードをクエリパラメータに含めてください。", 403

    # パスワードが一致した場合のみ、ページを表示
    
    lab_names = LAB_DATA['names']
    
    if not lab_names:
        print("Warning: Failed to load lab names, using dummy list.")
        lab_names = ["環境システム", "防災計画", "都市再生", "インフラ技術", "地域情報"] 
        
    return render_template('teacher_home.html', 
                           lab_names=lab_names,
                           all_urls=LAB_DATA['all_urls'])

@app.route('/teacher_start')
def teacher_start():
    """教員用スタートページを表示する"""
    return render_template('teacher_start.html')


@app.route('/teacher/sessions')
def teacher_sessions():
    """セッションごとの概要集リンク一覧を表示する"""
    
    session_data = LAB_DATA['session_urls']
    
    return render_template('lab_sessions.html', session_data=session_data)


@app.route('/<student_id>')
def student_page(student_id):
    """学生の提出状況確認ページを表示する"""
    try:
        # submission_controller.get_submission_statusは、Dropbox上のハッシュ値や提出状況を取得する関数と仮定
        thesis_status = submission_controller.get_submission_status(student_id, 'thesis')
        abstract_status = submission_controller.get_submission_status(student_id, 'abstract')
        
        links = get_shared_link_from_csv(student_id)
        
        # linksがNoneではない、かつリンクデータが存在する場合にshared_linkを設定
        if links:
            abstract_status['shared_link'] = links.get('abstract_link', "")
            thesis_status['shared_link'] = links.get('thesis_link', "")
        else:
            abstract_status['shared_link'] = ""
            thesis_status['shared_link'] = ""

        status_data = {
            'thesis': thesis_status,
            'abstract': abstract_status
        }

        # index.htmlにデータを渡してレンダリング
        return render_template('index.html', 
                               status=status_data, 
                               student_id=student_id)
    except Exception as e:
        print(f"Error in student_page: {e}")
        return jsonify({"error": f"サーバーエラーが発生しました: {str(e)}"}), 500


@app.route('/teacher/status/<lab_name>')
def lab_submission_status(lab_name):
    """
    研究室ごとの提出状況ページを表示する
    """
    # URLエンコードされた研究室名をデコード
    decoded_lab_name = unquote(lab_name)
    
    lab_id = LAB_DATA['name_to_id'].get(decoded_lab_name)
    
    if lab_id is None:
        return jsonify({"error": f"研究室名 '{decoded_lab_name}' が見つかりません。"}), 404

    students_in_lab = LAB_DATA['students_by_lab_id'].get(lab_id, [])
    
    # 研究室ごとの概要集URLを取得
    lab_urls = LAB_DATA['lab_urls'].get(decoded_lab_name, {'abstract_url': None, 'thesis_url': None})
    
    # セッション別概要集URLデータを取得
    session_urls = LAB_DATA['session_urls'] 
    
    processed_students = []

    for student_info in students_in_lab:
        student_id = student_info['id']
        student_name = student_info['name']
        
        # 3. 提出ステータス (ローカルDropboxフォルダのハッシュ値) を取得
        thesis_status = submission_controller.get_submission_status(student_id, 'thesis')
        abstract_status = submission_controller.get_submission_status(student_id, 'abstract')
        
        # 4. CSVから共有リンクを取得
        links = get_shared_link_from_csv(student_id)
        
        # 5. EMPTY_FILE_HASHによる真の提出済み判定
        # ハッシュがEMPTY_FILE_HASHと同じでなければ、提出済みと判定
        abstract_is_truly_submitted = (abstract_status['hash'].lower() != EMPTY_FILE_HASH.lower())
        thesis_is_truly_submitted = (thesis_status['hash'].lower() != EMPTY_FILE_HASH.lower())
        
        # 6. 承認状態の取得
        approved_status = LAB_DATA['approved_status'].get(student_id, {'abstract': False, 'thesis': False})

        # 7. データの整形
        # CSVのリンクを取得。linksがNoneの場合は空文字列を使用。
        abstract_link_from_csv = links.get('abstract_link', "") if links else ""
        thesis_link_from_csv = links.get('thesis_link', "") if links else ""

        # 提出済みであり、かつCSVから有効なリンクが取得できた場合のみ、リンクを有効にする
        final_abstract_link = abstract_link_from_csv if abstract_is_truly_submitted and abstract_link_from_csv else ""
        final_thesis_link = thesis_link_from_csv if thesis_is_truly_submitted and thesis_link_from_csv else ""


        processed_students.append({
            'student_id': student_id,
            'student_name': student_name,
            'abstract_submitted': abstract_is_truly_submitted,
            'thesis_submitted': thesis_is_truly_submitted,
            'abstract_link': final_abstract_link, 
            'thesis_link': final_thesis_link,
            'abstract_approved': approved_status['abstract'],
            'thesis_approved': approved_status['thesis'],
            'lab_id': lab_id,
            'lab_name': decoded_lab_name
        })
        
    return render_template('lab_status.html', 
                           lab_name=decoded_lab_name, 
                           students=processed_students,
                           lab_urls=lab_urls,
                           session_urls=session_urls)


@app.route('/api/verify_hash', methods=['POST'])
def verify_hash():
    """ハッシュ値の照合とログ記録を行うAPIエンドポイント"""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'ファイルがアップロードされていません'}), 400

        student_id = request.form.get('student_id')
        file_type = request.form.get('file_type')
        file = request.files['file']
        
        # pdf_controller.pyの比較関数を呼び出す
        result = pdf_controller.compare_hashes(file, student_id, file_type)
        return jsonify(result)
    except Exception as e:
        print(f"Error in /api/verify_hash: {e}")
        return jsonify({"error": f"ハッシュ照合エラー: {str(e)}"}), 500


@app.route('/api/approve', methods=['POST'])
def approve_submission():
    """
    承認ステータスをトグル（切り替え）で更新し、CSVに書き出すAPIエンドポイント
    """
    try:
        data = request.get_json()
        student_id = data.get('student_id')
        file_type = data.get('file_type')
        lab_id = data.get('lab_id')
        lab_name = data.get('lab_name')
        
        if not all([student_id, file_type, lab_id, lab_name]):
            return jsonify({'error': '必須パラメータが不足しています。'}), 400

        # 1. メモリ上の承認状態をトグル (反転) する
        current_status = LAB_DATA['approved_status'].get(student_id, {'abstract': False, 'thesis': False})
        
        # 辞書から取得する際にキーが存在しない場合を考慮
        new_approved_state = not current_status.get(file_type, False)
        
        # 更新
        current_status[file_type] = new_approved_state
        LAB_DATA['approved_status'][student_id] = current_status
        
        # 2. CSVファイル (sheet2.csv) の更新
        # lab_idとlab_nameを正しく渡す
        success = submission_controller.update_approved_csv(
            APPROVED_STUDENTS_CSV,
            student_id,
            lab_id,
            lab_name,
            LAB_DATA['approved_status']
        )

        if success:
            return jsonify({
                'success': True, 
                'approved': new_approved_state,
                'student_id': student_id, 
                'file_type': file_type
            })
        else:
            return jsonify({'success': False, 'error': 'CSVファイルへの書き込みに失敗しました。'}), 500

    except Exception as e:
        print(f"Approval failed: {e}")
        return jsonify({"error": f"承認処理中にエラーが発生しました: {str(e)}"}), 500


@app.route('/api/get_history/<student_id>/<file_type>')
def get_history(student_id, file_type):
    """照合履歴を取得するAPIエンドポイント"""
    try:
        history = pdf_controller.get_log_history(student_id, file_type)
        return jsonify(history)
    except Exception as e:
        print(f"Error in /api/get_history: {e}")
        return jsonify({"error": f"履歴取得エラー: {str(e)}"}), 500

if __name__ == '__main__':
    # 実行する際のパスを相対的に解決するために、以下のように変更
    # このファイルが app/ui/app.py にある場合、templates フォルダを探す
    
    # 適切なテンプレートフォルダが設定されていることを確認
    if 'templates' not in app.template_folder:
        print(f"Warning: Template folder is set to {app.template_folder}. Ensure template files are correctly placed.")
        
    app.run(debug=True)