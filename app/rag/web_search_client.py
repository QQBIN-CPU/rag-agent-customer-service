"""
Web 搜索客户端：当本地知识库召回不足时，调第三方搜索 API 补充召回。

【设计要点】
- 对外只暴露 search(query) -> list[Document]，和本地两路接口对齐
- 失败/超时直接返回空列表，不抛异常——Web 召回是锦上添花，不能拖垮主流程
- 调用前对 query 脱敏（手机号/邮箱），避免把用户隐私发给第三方
- 当前实现：HTTP 直连博查搜索（bochaai.com，国内直连）
- 后续要换成 MCP server 时，只改本文件，HybridRetriever 不用动
"""
import re
import os
import requests
from langchain_core.documents import Document
from app.utils.logger_handler import logger
class WebSearchClient:
    def __init__(
        self,
        api_key:str|None = None,
        top_k:int = 5,
        timeout:int = 3,
    ):
      self.api_key = api_key or os.getenv("BOCHA_API_KEY", "")
      self.top_k = top_k
      self.timeout = timeout
      self.endpoint="https://api.bochaai.com/v1/web-search"
      if not self.api_key:
          logger.warning("[webSearch]未配置api_key,Web召回将始终放回为空")
    def search(self,query:str)->list[Document]:
        """
        调 Web 搜索，返回 top_k 条网页结果。
        每条转成 LangChain Document，metadata 标 source=web。
        任何异常都返回空列表，不抛。
        """
        if not self.api_key:
            return []
        safe_query=self._sanitize(query)
        try:
            resp=requests.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"query": safe_query,
                      "freshness":"oneYear",
                      "summary":True,
                      "count":self.top_k,
                      },
                timeout = self.timeout,
            )
            resp.raise_for_status()
            data=resp.json()
            print("【博查原始返回】", data)
        except Exception as e:
            logger.warning(f"[WebSearch]调用失败，跳过Web召回：{e}")
            return []
        items=(
            data.get("data",{})
            .get("webPages",{})
            .get("value",[])
        )
        docs:list[Document]=[]
        for i,item in enumerate(items):
            title=item.get("name","")or""
            url=item.get("url","")or""
            snippet=item.get("snippet")or item.get("summary")or ""
            content=f"【网页】{title}\n{snippet}\n来源: {url}"
            docs.append(Document(
                page_content=content,
                metadata={"source":"web","url":url,"web_rank":i+1}
            ))
        logger.info(f"[WebSearch]召回{len(docs)}条网页结果 (query={safe_query[:30]}...")
        return docs


    @staticmethod
    def _sanitize(text:str)->str:
        """脱敏：手机号、邮箱替换成占位符，不发给第三方"""
        text=re.sub(r"1[3-9]\d{9}","[手机号]",text)
        text=re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[邮箱]", text)
        return text
