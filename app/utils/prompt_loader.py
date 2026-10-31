"""
提示词加载模块：根据 prompts.yml 配置加载提示词文本。
"""
from app.utils.config_handler import prompts_conf
from app.utils.path_tool import get_abs_path
from app.utils.logger_handler import logger


def load_system_prompts():
    try:
        system_prompt_path = get_abs_path(prompts_conf["main_prompt_path"])
    except KeyError as e:
        logger.error("[load_system_prompts]在yaml配置项中没有main_prompt_path配置项")
        raise e
    try:
        return open(system_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_system_prompts]解析系统提示词出错，{str(e)}")
        raise e


def load_rag_prompts():
    try:
        rag_prompt_path = get_abs_path(prompts_conf["rag_summarize_prompt_path"])
    except KeyError as e:
        logger.error("[load_rag_prompts]在yaml配置项中没有rag_summarize_prompt_path配置项")
        raise e
    try:
        return open(rag_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_rag_prompts]解析RAG总结提示词出错，{str(e)}")
        raise e


def load_report_prompts():
    try:
        report_prompt_path = get_abs_path(prompts_conf["report_prompt_path"])
    except KeyError as e:
        logger.error("[load_report_prompts]在yaml配置项中没有report_prompt_path配置项")
        raise e
    try:
        return open(report_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_report_prompts]解析报告生成提示词出错，{str(e)}")
        raise e


def load_plan_prompts():
    """加载任务规划提示词（Plan-and-Execute 的规划阶段用）"""
    try:
        plan_prompt_path = get_abs_path(prompts_conf["plan_prompt_path"])
    except KeyError as e:
        logger.error("[load_plan_prompts]在yaml配置项中没有plan_prompt_path配置项")
        raise e
    try:
        return open(plan_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_plan_prompts]解析规划提示词出错，{str(e)}")
        raise e


def load_reflection_prompts():
    """加载反思提示词（Reflection 工具结果审查用）"""
    try:
        reflection_prompt_path = get_abs_path(prompts_conf["reflection_prompt_path"])
    except KeyError as e:
        logger.error("[load_reflection_prompts]在yaml配置项中没有reflection_prompt_path配置项")
        raise e
    try:
        return open(reflection_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_reflection_prompts]解析反思提示词出错，{str(e)}")
        raise e


def load_memory_extract_prompts():
    """加载记忆提取提示词（after_agent 自动提取用户记忆用）"""
    try:
        memory_extract_prompt_path = get_abs_path(prompts_conf["memory_extract_prompt_path"])
    except KeyError as e:
        logger.error("[load_memory_extract_prompts]在yaml配置项中没有memory_extract_prompt_path配置项")
        raise e
    try:
        return open(memory_extract_prompt_path, "r", encoding="utf-8").read()
    except Exception as e:
        logger.error(f"[load_memory_extract_prompts]解析记忆提取提示词出错，{str(e)}")
        raise e


if __name__ == '__main__':
    print(load_memory_extract_prompts())
