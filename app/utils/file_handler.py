"""
文件处理工具：MD5 计算、目录遍历、文档加载器封装。
"""
import os
import hashlib

from app.utils.logger_handler import logger
from langchain_core.documents import Document
from langchain_community.document_loaders import  TextLoader
from app.rag.structured_parser import parse_pdf

def get_file_md5_hex(filepath: str):
    """获取文件的 MD5 十六进制字符串"""
    if not os.path.exists(filepath):
        logger.error(f"[md5计算]文件{filepath}不存在")
        return
    if not os.path.isfile(filepath):
        logger.error(f"[md5计算]路径{filepath}不是文件")
        return
    md5_obj = hashlib.md5()
    chunk_size = 4096  # 4KB 分片，避免大文件占满内存
    try:
        with open(filepath, "rb") as f:
            while chunk := f.read(chunk_size):
                md5_obj.update(chunk)
            md5_hex = md5_obj.hexdigest()
            return md5_hex
    except Exception as e:
        logger.error(f"计算文件{filepath}md5失败，{str(e)}")
        return None


def listdir_with_allowed_type(path: str, allowed_types: tuple[str]):
    """递归返回文件夹内指定后缀的文件列表（含子目录）"""
    files = []
    if not os.path.isdir(path):
        logger.error(f"[listdir_with_allowed_type]{path}不是文件夹")
        return allowed_types
    for root, _dirs, filenames in os.walk(path):
        for f in filenames:
            if f.endswith(allowed_types):
                files.append(os.path.join(root, f))
    return tuple(files)


def pdf_loader(filepath: str, passwd=None) -> list[Document]:
    """用 pdfplumber 解析 PDF，返回 LangChain Document 列表。
        注意：返回格式和原来 PyPDFLoader 不同——这里返回 blocks，
        需要在 vector_store 里再走 StructuredChunker。
        """
    return parse_pdf(filepath)  # 返回 list[dict] blocks


def txt_loader(filepath: str) -> list[Document]:
    return TextLoader(filepath, encoding="utf-8").load()
