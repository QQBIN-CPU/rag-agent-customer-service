"""
为整个工程提供统一的绝对路径。

重构说明：代码迁移到 app 包后，本文件位于 app/utils/path_tool.py，
需要向上回溯三级（app/utils -> app -> 项目根）才能定位到项目根目录。
"""
import os


def get_project_root() -> str:
    """
    获取项目根目录（包含 config/、data/、prompts/、app/ 的目录）
    :return: 项目根目录绝对路径
    """
    # app/utils/path_tool.py -> app/utils -> app -> 项目根
    current_file = os.path.abspath(__file__)
    current_dir = os.path.dirname(current_file)   # app/utils
    app_dir = os.path.dirname(current_dir)        # app
    project_root = os.path.dirname(app_dir)       # 项目根
    return project_root


def get_abs_path(relative_path: str) -> str:
    """
    传入相对于项目根目录的路径，返回绝对路径
    :param relative_path: 相对路径
    :return: 绝对路径
    """
    return os.path.join(get_project_root(), relative_path)


if __name__ == '__main__':
    print(get_project_root())
    print(get_abs_path("config/rag.yml"))
