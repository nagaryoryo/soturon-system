import hashlib

def calculate_hash(data):
    """バイト列からMD5ハッシュ値を計算する"""
    return hashlib.md5(data).hexdigest()